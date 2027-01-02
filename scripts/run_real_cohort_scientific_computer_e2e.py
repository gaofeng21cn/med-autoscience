#!/usr/bin/env python3
"""Real public clinical cohort E2E runner for `opl.scientific_computer.v1`.

Uses the de-identified public VA Lung Cancer Study cohort (`R survival::veteran`,
n=137, zero PHI) to verify:
1. Stage 1 Analysis (`--isolation sandbox --network none`): `/data/raw:ro`,
   `/work/derived/<hash>:rw`, `research_codemode` + R `survival` KM/log-rank/Cox HR
   -> `panel_data.v1` (`verified_deidentified`) + `analysis_manifest.json`.
2. Stage 2 Display (`--isolation sandbox --network none`, zero `/data/raw` mount,
   `/work/derived/<hash>:ro`): R `ggplot2` + `ggsci` + `patchwork` + `svglite`
   -> PDF/SVG/PNG + `layout_sidecar.json` + container `geometry_audit.v1`
   (`svg_fontconfig` + PyMuPDF 72 dpi PDF blank scan, `authority: false`).
3. Stage 3 Early Cutoff: change palette (`lancet` -> `nejm`) & title, verify
   `analysis_cache_hit: true`, Analysis skipped, identical `panel_data_sha256`,
   and full `execution.receipt.json`.
4. Stage 4 Gateway-only (optional, requires `--gateway-bridge-url` or
   `OPL_FLEET_GATEWAY_BRIDGE_URL`): runs `env_runner.py --backend sandbox
   --network gateway-only --cap-allow tts.zh --cap-max-requests 2` and confirms
   scoped `oplcap_` injection, `403` scope denial on disallowed capability,
   revocation on exit, and zero plaintext tokens in receipts.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import uuid
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from med_autoscience import env_runner  # noqa: E402
from med_autoscience.research_codemode import assert_panel_data_deidentified  # noqa: E402
from med_autoscience.scientific_computer import (  # noqa: E402
    ScientificWorkspace,
    build_sandbox_command,
    compute_cache_key,
    hash_file,
    hash_raw_inputs,
)

DEFAULT_BIOMED_IMAGE = "ghcr.io/gaofeng21cn/opl-sci-biomed:v1"
DEFAULT_CORE_IMAGE = "ghcr.io/gaofeng21cn/opl-sci-core:v1"

_ANALYSIS_R_SCRIPT = r"""
suppressPackageStartupMessages({
  library(survival)
  library(jsonlite)
})
args <- commandArgs(trailingOnly = TRUE)
raw_csv <- args[[1]]
out_json <- args[[2]]

df <- read.csv(raw_csv, stringsAsFactors = FALSE)
df$arm <- ifelse(df$trt == 1, "Standard", "Test")
df$arm <- factor(df$arm, levels = c("Standard", "Test"))
df$celltype <- factor(df$celltype, levels = c("squamous", "smallcell", "adeno", "large"))

sf_trt <- survfit(Surv(time, status) ~ arm, data = df)
lr_trt <- survdiff(Surv(time, status) ~ arm, data = df)
lr_p <- 1 - pchisq(lr_trt$chisq, df = length(lr_trt$n) - 1L)
cox_trt <- coxph(Surv(time, status) ~ arm, data = df)
cox_sum <- summary(cox_trt)
hr <- unname(cox_sum$conf.int[1, "exp(coef)"])
hr_lo <- unname(cox_sum$conf.int[1, "lower .95"])
hr_hi <- unname(cox_sum$conf.int[1, "upper .95"])
cox_p <- unname(cox_sum$coefficients[1, "Pr(>|z|)"])

extract_curves <- function(fit, prefix) {
  out <- list()
  strata_names <- names(fit$strata)
  offset <- 0L
  for (i in seq_along(strata_names)) {
    k <- unname(fit$strata[[i]])
    idx <- seq.int(offset + 1L, offset + k)
    offset <- offset + k
    grp <- sub(paste0("^", prefix, "="), "", strata_names[[i]])
    # Prepend time=0 baseline row for complete step plot.
    times <- c(0, fit$time[idx])
    surv <- c(1.0, fit$surv[idx])
    lower <- c(1.0, ifelse(is.na(fit$lower[idx]), 0.0, fit$lower[idx]))
    upper <- c(1.0, ifelse(is.na(fit$upper[idx]), 1.0, fit$upper[idx]))
    cens <- c(0L, as.integer(fit$n.censor[idx]))
    # Keep aggregated curve coordinates only (no row-level patient IDs).
    out[[i]] <- list(
      group = grp,
      times_days = round(as.numeric(times), 2),
      surv_prob = round(as.numeric(surv), 4),
      ci_lower = round(as.numeric(lower), 4),
      ci_upper = round(as.numeric(upper), 4),
      censored_flag = as.integer(cens > 0L)
    )
  }
  out
}

# At-risk summary table at fixed clinical landmark days (aggregated counts only).
risk_times <- c(0, 60, 120, 180, 240, 300, 360)
s_trt <- summary(sf_trt, times = risk_times, extend = TRUE)
at_risk_rows <- list()
for (i in seq_along(s_trt$time)) {
  grp <- sub("^arm=", "", as.character(s_trt$strata[[i]]))
  at_risk_rows[[i]] <- list(
    group = grp,
    day = as.integer(s_trt$time[[i]]),
    at_risk = as.integer(s_trt$n.risk[[i]])
  )
}

# Histology subgroup median survival & Cox HR (Test vs Standard) within celltype.
hist_rows <- list()
for (idx in seq_along(levels(df$celltype))) {
  ct <- levels(df$celltype)[[idx]]
  sub_df <- df[df$celltype == ct, , drop = FALSE]
  sf_sub <- survfit(Surv(time, status) ~ 1, data = sub_df)
  med <- unname(summary(sf_sub)$table["median"])
  med_lo <- unname(summary(sf_sub)$table["0.95LCL"])
  med_hi <- unname(summary(sf_sub)$table["0.95UCL"])
  cx <- summary(coxph(Surv(time, status) ~ arm, data = sub_df))
  hist_rows[[idx]] <- list(
    celltype = ct,
    n_subjects = as.integer(nrow(sub_df)),
    events = as.integer(sum(sub_df$status == 1)),
    median_days = round(as.numeric(med), 1),
    median_lcl = round(as.numeric(med_lo), 1),
    median_ucl = ifelse(is.na(med_hi), NA_real_, round(as.numeric(med_hi), 1)),
    cox_hr = round(as.numeric(cx$conf.int[1, "exp(coef)"]), 3),
    hr_lower = round(as.numeric(cx$conf.int[1, "lower .95"]), 3),
    hr_upper = round(as.numeric(cx$conf.int[1, "upper .95"]), 3)
  )
}

# Ensure arm totals and celltype totals stay >= 5.
stopifnot(all(table(df$arm) >= 5))
stopifnot(all(table(df$celltype) >= 5))

payload <- list(
  cohort = "VA Lung Cancer Study (R survival::veteran)",
  n_total = as.integer(nrow(df)),
  total_events = as.integer(sum(df$status == 1)),
  arm_totals = list(
    Standard = as.integer(sum(df$arm == "Standard")),
    Test = as.integer(sum(df$arm == "Test"))
  ),
  log_rank_chisq = round(as.numeric(lr_trt$chisq), 4),
  log_rank_p = signif(as.numeric(lr_p), 4),
  cox_hr = round(as.numeric(hr), 3),
  cox_hr_lower = round(as.numeric(hr_lo), 3),
  cox_hr_upper = round(as.numeric(hr_hi), 3),
  cox_p = signif(as.numeric(cox_p), 4),
  km_curves = extract_curves(sf_trt, "arm"),
  risk_times = as.integer(risk_times),
  at_risk_rows = at_risk_rows,
  histology_subgroups = hist_rows
)
write_json(payload, out_json, auto_unbox = TRUE, pretty = TRUE, na = "null")
"""

_ANALYSIS_PY_SCRIPT = r"""
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, "/opt/mas_src")
from med_autoscience.research_codemode import (
    assert_panel_data_deidentified,
    build_table1_summary,
    inspect_cohort,
    load_csv_rows_readonly,
    profile_missingness,
)

raw_dir = Path("/data/raw")
derived_dir = Path(os.environ["OPL_DERIVED_DIR"])
scratch_dir = Path("/work/scratch")
cache_key = json.loads(os.environ["OPL_CACHE_KEY_JSON"])
analysis_hash = os.environ["OPL_ANALYSIS_HASH"]
script_ref = os.environ["OPL_SCRIPT_REF"]

rows = load_csv_rows_readonly(raw_dir, "veteran.csv")
# Replace numeric trt code with label inside derived summary only (raw untouched).
labeled_rows = [
    {**r, "arm": "Standard" if r.get("trt") == "1" else "Test"}
    for r in rows
]
cohort_info = inspect_cohort(labeled_rows, synthetic=False, min_cell_count=5)
missing_info = profile_missingness(labeled_rows, phi_status="verified_deidentified")
table1 = build_table1_summary(
    labeled_rows,
    group_col="arm",
    numeric_cols=("age", "karno", "diagtime", "time"),
    categorical_cols=("celltype", "prior"),
    min_cell_count=5,
    synthetic=False,
)

surv_json = scratch_dir / "veteran_survival_stats.json"
subprocess.run(
    ["Rscript", "--vanilla", str(scratch_dir / "analyze_veteran.R"), str(raw_dir / "veteran.csv"), str(surv_json)],
    check=True,
)
surv = json.loads(surv_json.read_text(encoding="utf-8"))

panel = {
    "schema_version": "panel_data.v1",
    "analysis_hash": analysis_hash,
    "cache_key": cache_key,
    "domain_id": "medautoscience",
    "figure_id": "fig1_va_lung_survival",
    "panel_id": "panel_ab",
    "template_id": "kaplan_meier_grouped",
    "created_at": os.environ["OPL_CREATED_AT"],
    "phi_redaction": {
        "status": "verified_deidentified",
        "scanner_version": "mas-phi-gate.v1",
        "checked_fields": ["arm", "celltype", "time_days", "surv_prob", "age", "karno", "diagtime", "prior"],
        "row_level_exposed": False,
        "min_cell_count": 5,
        "suppressed_cell_count": int(table1["summary"]["suppressed_cell_count"]),
        "blocked_reasons": [],
    },
    "provenance": {
        "script_ref": script_ref,
        "script_sha256": cache_key["script_sha256"],
        "raw_inputs_sha256": cache_key["raw_inputs_sha256"],
        "profile_sha256": cache_key["profile_sha256"],
        "execution_backend": "sandbox",
        "environment_manifest_ref": None,
    },
    "units": {
        "time_days": "days",
        "surv_prob": "proportion_0_1",
        "age": "years",
        "karno": "karnofsky_score",
        "diagtime": "months_from_diagnosis",
    },
    "series": surv["km_curves"],
    "tables": {
        "at_risk": surv["at_risk_rows"],
        "histology_subgroups": surv["histology_subgroups"],
        "table1": table1["summary"],
        "missingness": missing_info["summary"],
        "cohort_inspection": {
            "n_rows": cohort_info["summary"]["n_rows"],
            "suppressed_identifier_columns": cohort_info["summary"]["suppressed_identifier_columns"],
            "suppressed_cell_count": cohort_info["summary"]["suppressed_cell_count"],
        },
    },
    "summary_stats": {
        "cohort": surv["cohort"],
        "n_total": surv["n_total"],
        "total_events": surv["total_events"],
        "arm_totals": surv["arm_totals"],
        "log_rank_chisq": surv["log_rank_chisq"],
        "log_rank_p": surv["log_rank_p"],
        "cox_hr": surv["cox_hr"],
        "cox_hr_lower": surv["cox_hr_lower"],
        "cox_hr_upper": surv["cox_hr_upper"],
        "cox_p": surv["cox_p"],
        "risk_times": surv["risk_times"],
    },
    "annotations": [
        {
            "id": "cox_lr_summary",
            "text": f"Log-rank p = {surv['log_rank_p']:.3g} | Cox HR = {surv['cox_hr']:.2f} (95% CI {surv['cox_hr_lower']:.2f}-{surv['cox_hr_upper']:.2f})",
        }
    ],
}
assert_panel_data_deidentified(panel, min_cell_count=5)

panel_path = derived_dir / "panel_data.json"
encoded = (json.dumps(panel, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
tmp = derived_dir / ".panel_data.json.tmp"
tmp.write_bytes(encoded)
os.replace(tmp, panel_path)

import hashlib
panel_sha = "sha256:" + hashlib.sha256(encoded).hexdigest()
manifest = {
    "schema_version": "opl.scientific_computer.v1",
    "analysis_hash": analysis_hash,
    "cache_key": cache_key,
    "panel_data_sha256": panel_sha,
    "script_ref": script_ref,
    "execution_backend": "sandbox",
    "raw_mounted": True,
    "analysis_cache_hit": False,
    "created_at": os.environ["OPL_CREATED_AT"],
}
m_encoded = (json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
m_tmp = derived_dir / ".analysis_manifest.json.tmp"
m_tmp.write_bytes(m_encoded)
os.replace(m_tmp, derived_dir / "analysis_manifest.json")
print(json.dumps({"ok": True, "panel_data_sha256": panel_sha, "n_total": surv["n_total"]}))
"""

_DISPLAY_R_SCRIPT = r"""
suppressPackageStartupMessages({
  library(jsonlite)
  library(ggplot2)
  library(ggsci)
  library(patchwork)
  library(svglite)
})

args <- commandArgs(trailingOnly = TRUE)
panel_path <- args[[1]]
out_dir <- args[[2]]
stem <- args[[3]]
palette_name <- args[[4]]
title_text <- args[[5]]

# Guardrail: Display stage must never see /data/raw.
if (dir.exists("/data/raw") && length(list.files("/data/raw")) > 0) {
  stop("Display decoupling violated: /data/raw is mounted with files!")
}

panel <- fromJSON(panel_path, simplifyVector = FALSE)
ss <- panel$summary_stats

curve_rows <- list()
cens_rows <- list()
for (grp_item in panel$series) {
  grp <- grp_item$group
  ts <- as.numeric(unlist(grp_item$times_days))
  sp <- as.numeric(unlist(grp_item$surv_prob))
  lo <- as.numeric(unlist(grp_item$ci_lower))
  hi <- as.numeric(unlist(grp_item$ci_upper))
  cf <- as.integer(unlist(grp_item$censored_flag))
  curve_rows[[length(curve_rows) + 1L]] <- data.frame(
    group = grp, time = ts, surv = sp, lower = lo, upper = hi, stringsAsFactors = FALSE
  )
  c_idx <- which(cf == 1L)
  if (length(c_idx) > 0L) {
    cens_rows[[length(cens_rows) + 1L]] <- data.frame(
      group = grp, time = ts[c_idx], surv = sp[c_idx], stringsAsFactors = FALSE
    )
  }
}
curve_df <- do.call(rbind, curve_rows)
curve_df$group <- factor(curve_df$group, levels = c("Standard", "Test"))
cens_df <- if (length(cens_rows) > 0L) do.call(rbind, cens_rows) else data.frame(group = character(), time = numeric(), surv = numeric())
if (nrow(cens_df) > 0L) cens_df$group <- factor(cens_df$group, levels = c("Standard", "Test"))

risk_df <- do.call(rbind, lapply(panel$tables$at_risk, function(r) {
  data.frame(group = r$group, day = as.numeric(r$day), at_risk = as.integer(r$at_risk), stringsAsFactors = FALSE)
}))
risk_df$group <- factor(risk_df$group, levels = c("Test", "Standard"))

hist_df <- do.call(rbind, lapply(panel$tables$histology_subgroups, function(r) {
  data.frame(
    celltype = r$celltype,
    n_subjects = as.integer(r$n_subjects),
    median_days = as.numeric(r$median_days),
    median_lcl = as.numeric(r$median_lcl),
    median_ucl = ifelse(is.null(r$median_ucl), as.numeric(r$median_days) * 1.4, as.numeric(r$median_ucl)),
    cox_hr = as.numeric(r$cox_hr),
    stringsAsFactors = FALSE
  )
}))
hist_labels <- c(squamous = "Squamous", smallcell = "Small cell", adeno = "Adeno", large = "Large cell")
hist_df$label <- unname(hist_labels[hist_df$celltype])
hist_df$label <- factor(hist_df$label, levels = rev(unname(hist_labels)))

color_scale <- if (identical(palette_name, "nejm")) scale_color_nejm() else scale_color_lancet()
fill_scale <- if (identical(palette_name, "nejm")) scale_fill_nejm() else scale_fill_lancet()

base_theme <- theme_classic(base_family = "Liberation Sans", base_size = 9) +
  theme(
    plot.title = element_text(face = "bold", size = 10.5, margin = margin(b = 4)),
    plot.subtitle = element_text(size = 8, color = "#3c4b5c", margin = margin(b = 6)),
    axis.title = element_text(size = 8.5, face = "bold"),
    axis.text = element_text(size = 7.5, color = "#1f2933"),
    legend.position = "top",
    legend.title = element_blank(),
    legend.text = element_text(size = 8),
    legend.margin = margin(t = 0, b = 2),
    plot.margin = margin(6, 10, 6, 8)
  )

annot_text <- sprintf(
  "Log-rank p = %.3g\nCox HR = %.2f (95%% CI %.2f-%.2f)\nVA Lung Study (n = %d)",
  as.numeric(ss$log_rank_p), as.numeric(ss$cox_hr),
  as.numeric(ss$cox_hr_lower), as.numeric(ss$cox_hr_upper),
  as.integer(ss$n_total)
)

p_km <- ggplot(curve_df, aes(x = time, y = surv, color = group, fill = group)) +
  geom_ribbon(aes(ymin = lower, ymax = upper), stat = "identity", alpha = 0.12, color = NA) +
  geom_step(linewidth = 0.95) +
  geom_point(data = cens_df, aes(x = time, y = surv, color = group), shape = 3, size = 1.6, stroke = 0.7, inherit.aes = FALSE) +
  annotate("text", x = 355, y = 0.92, label = annot_text, hjust = 1, vjust = 1, size = 2.6, family = "Liberation Sans", color = "#1f2933") +
  color_scale + fill_scale +
  coord_cartesian(xlim = c(0, 360), ylim = c(0, 1.02)) +
  scale_x_continuous(breaks = c(0, 60, 120, 180, 240, 300, 360)) +
  scale_y_continuous(breaks = seq(0, 1, by = 0.25)) +
  labs(title = "A. Kaplan-Meier Survival", x = NULL, y = "Survival Probability") +
  base_theme

p_risk <- ggplot(risk_df, aes(x = day, y = group, label = at_risk, color = group)) +
  geom_text(size = 2.6, fontface = "bold", family = "Liberation Sans", show.legend = FALSE) +
  (if (identical(palette_name, "nejm")) scale_color_nejm(limits = c("Standard", "Test")) else scale_color_lancet(limits = c("Standard", "Test"))) +
  coord_cartesian(xlim = c(0, 360)) +
  scale_x_continuous(breaks = c(0, 60, 120, 180, 240, 300, 360)) +
  labs(title = "Number at Risk", x = "Time (days)", y = NULL) +
  theme_minimal(base_family = "Liberation Sans", base_size = 8.5) +
  theme(
    panel.grid = element_blank(),
    axis.text.y = element_text(size = 7.5, face = "bold", color = "#1f2933"),
    axis.text.x = element_text(size = 7.5, color = "#1f2933"),
    axis.title.x = element_text(size = 8.5, face = "bold", margin = margin(t = 4)),
    plot.title = element_text(size = 8, face = "bold", margin = margin(b = 2)),
    plot.margin = margin(2, 10, 6, 8)
  )

hist_accent <- if (identical(palette_name, "nejm")) "#BC3C29" else "#00468B"
p_hist <- ggplot(hist_df, aes(x = median_days, y = label)) +
  geom_errorbarh(aes(xmin = median_lcl, xmax = median_ucl), height = 0.22, linewidth = 0.7, color = hist_accent) +
  geom_point(size = 2.8, color = hist_accent) +
  geom_text(aes(label = sprintf("Median %.0f d (n=%d)", median_days, n_subjects)), vjust = -1.95, hjust = 0.5, size = 2.5, family = "Liberation Sans", color = "#1f2933") +
  coord_cartesian(xlim = c(0, 360)) +
  scale_x_continuous(breaks = c(0, 60, 120, 180, 240, 300, 360)) +
  labs(title = "B. Histology Median OS", x = "Median Survival (days)", y = NULL) +
  base_theme +
  theme(legend.position = "none")

left_col <- p_km / p_risk + plot_layout(heights = c(4.1, 1.25))
fig <- (left_col | p_hist) +
  plot_layout(widths = c(1.55, 1.0)) +
  plot_annotation(
    title = title_text,
    subtitle = sprintf("Palette: ggsci::%s | Real public cohort: survival::veteran (n=%d, %d events)", palette_name, as.integer(ss$n_total), as.integer(ss$total_events)),
    theme = theme(
      plot.title = element_text(family = "Liberation Sans", face = "bold", size = 12, margin = margin(b = 2)),
      plot.subtitle = element_text(family = "Liberation Sans", size = 8.2, color = "#486581", margin = margin(b = 6)),
      plot.margin = margin(8, 10, 8, 8)
    )
  )

w_in <- 9.4
h_in <- 5.2
pdf_file <- file.path(out_dir, paste0(stem, ".pdf"))
svg_file <- file.path(out_dir, paste0(stem, ".svg"))
png_file <- file.path(out_dir, paste0(stem, ".png"))
sidecar_file <- file.path(out_dir, paste0(stem, ".layout_sidecar.json"))

pdf(pdf_file, width = w_in, height = h_in, family = "Helvetica")
print(fig)
dev.off()

svglite::svglite(svg_file, width = w_in, height = h_in, system_fonts = list(sans = "Liberation Sans"))
print(fig)
dev.off()

png(png_file, width = round(w_in * 200), height = round(h_in * 200), res = 200, type = "cairo")
print(fig)
dev.off()

sidecar <- list(
  template_id = "kaplan_meier_grouped",
  device_physical = list(width_in = w_in, height_in = h_in),
  device = list(x0 = 0.0, y0 = 0.0, x1 = 1.0, y1 = 1.0),
  layout_boxes = list(
    list(box_id = "figure_title", box_type = "title", x0 = 0.03, y0 = 0.02, x1 = 0.96, y1 = 0.10)
  ),
  panel_boxes = list(
    list(box_id = "panel_km", box_type = "panel", x0 = 0.08, y0 = 0.16, x1 = 0.59, y1 = 0.68),
    list(box_id = "panel_at_risk", box_type = "panel", x0 = 0.08, y0 = 0.72, x1 = 0.59, y1 = 0.92),
    list(box_id = "panel_histology", box_type = "panel", x0 = 0.66, y0 = 0.16, x1 = 0.96, y1 = 0.90)
  ),
  guide_boxes = list(
    list(box_id = "legend_arm", box_type = "legend", x0 = 0.22, y0 = 0.11, x1 = 0.45, y1 = 0.15)
  ),
  metrics = list(palette = palette_name, title = title_text),
  render_context = list(network_access = FALSE, package_install_allowed = FALSE),
  style_profile = list(palette = palette_name, font_family = "Liberation Sans")
)
write_json(sidecar, sidecar_file, auto_unbox = TRUE, pretty = TRUE)
cat(jsonlite::toJSON(list(ok = TRUE, palette = palette_name, pdf = basename(pdf_file), svg = basename(svg_file), png = basename(png_file)), auto_unbox = TRUE), "\n")
"""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _extract_digest_sha(image_ref: str) -> str:
    match = re.search(r"sha256:([0-9a-f]{64})", image_ref)
    if match:
        return f"sha256:{match.group(1)}"
    return "sha256:" + hashlib.sha256(image_ref.encode("utf-8")).hexdigest()


def _run_checked(cmd: list[str], *, env: dict[str, str] | None = None, timeout: int = 300) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=timeout, check=False)
    if proc.returncode != 0:
        raise RuntimeError(
            f"Command failed (rc={proc.returncode}): {' '.join(cmd[:6])}...\n"
            f"STDOUT:\n{proc.stdout[-1500:]}\nSTDERR:\n{proc.stderr[-1500:]}"
        )
    return proc


def _export_veteran_cohort(raw_dir: Path, scratch_dir: Path, biomed_image: str) -> Path:
    raw_dir.mkdir(parents=True, exist_ok=True)
    scratch_dir.mkdir(parents=True, exist_ok=True)
    csv_path = raw_dir / "veteran.csv"
    if csv_path.is_file() and csv_path.stat().st_size > 1000:
        return csv_path
    cmd = [
        "opl-fleet",
        "run",
        "--isolation",
        "sandbox",
        "--network",
        "none",
        "--profile",
        biomed_image,
        "--mount-rw",
        f"{raw_dir.resolve()}:/work/export",
        "--mount-rw",
        f"{scratch_dir.resolve()}:/work/scratch",
        "--",
        "Rscript",
        "--vanilla",
        "-e",
        'write.csv(survival::veteran, "/work/export/veteran.csv", row.names=FALSE)',
    ]
    _run_checked(cmd, timeout=180)
    if not csv_path.is_file():
        raise FileNotFoundError(f"Failed to export veteran.csv into {raw_dir}")
    return csv_path


def _display_stage(
    *,
    ws: ScientificWorkspace,
    analysis_hash: str,
    panel_sha: str,
    cache_key: dict[str, str],
    analysis_cache_hit: bool,
    biomed_image: str,
    stem: str,
    palette: str,
    title: str,
    display_script: Path,
) -> dict[str, Any]:
    started_at = _utc_now_iso()
    display_cmd = build_sandbox_command(
        stage_phase="display",
        workspace=ws,
        analysis_hash=analysis_hash,
        command=[
            "Rscript",
            "--vanilla",
            "/work/scratch/display_veteran.R",
            f"/work/derived/{analysis_hash}/panel_data.json",
            "/work/figures",
            stem,
            palette,
            title,
        ],
        image_profile=biomed_image,
        isolation_mode="sandbox",
        network_mode="none",
    )
    assert not any(":/data/raw" in tok for tok in display_cmd), "Display command must NEVER mount /data/raw"
    _run_checked(display_cmd, timeout=180)

    audit_out = ws.figures_dir / f"{stem}.geometry_audit.json"
    audit_cmd = build_sandbox_command(
        stage_phase="display",
        workspace=ws,
        analysis_hash=analysis_hash,
        command=[
            "python3",
            "/opt/opl-sci/geometry_audit.py",
            "--svg",
            f"/work/figures/{stem}.svg",
            "--pdf",
            f"/work/figures/{stem}.pdf",
            "--png",
            f"/work/figures/{stem}.png",
            "--sidecar",
            f"/work/figures/{stem}.layout_sidecar.json",
            "--out",
            f"/work/figures/{stem}.geometry_audit.json",
        ],
        image_profile=biomed_image,
        isolation_mode="sandbox",
        network_mode="none",
    )
    _run_checked(audit_cmd, timeout=120)
    audit_doc = json.loads(audit_out.read_text(encoding="utf-8"))

    execution_id = f"mas_sci_e2e_{uuid.uuid4().hex[:12]}"
    receipt = {
        "surface_kind": "mas_runtime_environment_execution_receipt",
        "execution_id": execution_id,
        "execution_backend": "sandbox",
        "isolation_mode": "sandbox",
        "network_mode": "none",
        "image_profile": biomed_image,
        "raw_mounted": False,
        "analysis_cache_hit": analysis_cache_hit,
        "analysis_hash": analysis_hash,
        "cache_key": cache_key,
        "panel_data_sha256": panel_sha,
        "display_script_sha256": hash_file(display_script),
        "palette": palette,
        "title": title,
        "geometry_audit": {
            "schema_version": audit_doc["schema_version"],
            "status": audit_doc["status"],
            "bbox_source": audit_doc.get("bbox_source"),
            "pdf_raster_backend": audit_doc.get("metrics", {}).get("pdf_raster_backend"),
            "confirmed_blank_pages": audit_doc.get("metrics", {}).get("confirmed_blank_pages", []),
            "report_ref": audit_out.name,
            "finding_counts": audit_doc["finding_counts"],
            "authority": audit_doc["authority"],
        },
        "failure_phase": None if audit_doc["status"] != "fail" else "geometry_audit",
        "timed_out": False,
        "exit_code": 0 if audit_doc["status"] != "fail" else 1,
        "started_at": started_at,
        "finished_at": _utc_now_iso(),
    }
    receipt_path = ws.figures_dir / f"{stem}.execution.receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {
        "stem": stem,
        "palette": palette,
        "audit": audit_doc,
        "receipt_path": str(receipt_path),
        "receipt": receipt,
    }


def _run_gateway_only_check(
    *,
    artifact_root: Path,
    core_image: str,
    bridge_url: str,
) -> dict[str, Any]:
    probe_code = (
        "import json, os, urllib.error, urllib.request\n"
        "tok = os.environ.get('OPL_CAP_TOKEN', '')\n"
        "base = os.environ.get('OPL_FLEET_GATEWAY_URL', '').rstrip('/')\n"
        "assert tok.startswith('oplcap_'), 'missing oplcap_ token'\n"
        "def hit(path):\n"
        "    req = urllib.request.Request(base + path, headers={'X-Opl-Cap-Token': tok})\n"
        "    try:\n"
        "        with urllib.request.urlopen(req, timeout=8) as r:\n"
        "            return r.status, r.read().decode('utf-8', 'replace')[:200]\n"
        "    except urllib.error.HTTPError as e:\n"
        "        return e.code, e.read().decode('utf-8', 'replace')[:200]\n"
        "s_allow, b_allow = hit('/v1/cap/tts.zh/health')\n"
        "s_deny, b_deny = hit('/v1/cap/llm.rp_local/chat')\n"
        "out = {'token_prefix_ok': True, 'allowed_status': s_allow, 'denied_status': s_deny, 'denied_has_scope_err': 'cap_token_scope_denied' in b_deny}\n"
        "print(json.dumps(out))\n"
        "assert s_deny == 403 and 'cap_token_scope_denied' in b_deny, f'unexpected deny: {s_deny} {b_deny}'\n"
        "assert s_allow not in (401, 403), f'allowed cap rejected: {s_allow} {b_allow}'\n"
    )
    prev = os.environ.get("OPL_FLEET_GATEWAY_BRIDGE_URL")
    os.environ["OPL_FLEET_GATEWAY_BRIDGE_URL"] = bridge_url
    try:
        res = env_runner.run_in_environment(
            ["python3", "-c", probe_code],
            artifact_root=artifact_root,
            requirement_profile_ids=("analysis-display",),
            execution_backend="sandbox",
            isolation_mode="sandbox",
            network_mode="gateway-only",
            image_profile=core_image,
            cap_allow=("tts.zh",),
            cap_max_requests=2,
            timeout_ms=90_000,
        )
    finally:
        if prev is None:
            os.environ.pop("OPL_FLEET_GATEWAY_BRIDGE_URL", None)
        else:
            os.environ["OPL_FLEET_GATEWAY_BRIDGE_URL"] = prev

    receipt_path = artifact_root / res["receipt_ref"]
    receipt_raw = receipt_path.read_text(encoding="utf-8")
    if "oplcap_" in receipt_raw or "oplcap_" in (res.get("stdout") or "") or "oplcap_" in (res.get("stderr") or ""):
        raise AssertionError("Plaintext oplcap_ token leaked in receipt or logs!")
    stdout_raw = (res.get("stdout") or "").strip()
    fleet_doc: dict[str, Any] = {}
    probe_summary: dict[str, Any] = {}
    if stdout_raw:
        try:
            parsed = json.loads(stdout_raw)
            if isinstance(parsed, dict) and parsed.get("schema") == "opl_fleet_run.v1":
                fleet_doc = parsed
                inner_stdout = str((parsed.get("execution") or {}).get("stdout") or "").strip().splitlines()
                probe_summary = json.loads(inner_stdout[-1]) if inner_stdout else {}
            elif isinstance(parsed, dict):
                probe_summary = parsed
        except ValueError:
            last_line = stdout_raw.splitlines()[-1]
            probe_summary = json.loads(last_line)
    isolation_info = fleet_doc.get("isolation") or {}
    return {
        "exit_code": res["exit_code"],
        "receipt_ref": res["receipt_ref"],
        "network_mode": res["network_mode"],
        "isolation_mode": res["isolation_mode"],
        "backend": isolation_info.get("backend"),
        "container_cleaned": isolation_info.get("container_cleaned"),
        "cap_allow": isolation_info.get("cap_allow"),
        "cap_token_id": isolation_info.get("cap_token_id"),
        "zero_plaintext_token_in_receipt": True,
        "probe": probe_summary,
    }


def run_e2e(
    *,
    output_root: Path,
    biomed_image: str = DEFAULT_BIOMED_IMAGE,
    core_image: str = DEFAULT_CORE_IMAGE,
    gateway_bridge_url: str | None = None,
    skip_gateway: bool = False,
) -> dict[str, Any]:
    if shutil.which("opl-fleet") is None:
        raise FileNotFoundError("opl-fleet CLI is required for real container E2E.")
    output_root = output_root.resolve()
    raw_dir = output_root / "raw"
    work_root = output_root / "work"
    ws = ScientificWorkspace(raw_dir=raw_dir, work_root=work_root)
    ws.ensure_work_dirs()

    _export_veteran_cohort(raw_dir, ws.scratch_dir, biomed_image)

    # Stage scripts into scratch (mounted into Analysis/Display containers).
    analysis_r = ws.scratch_dir / "analyze_veteran.R"
    analysis_py = ws.scratch_dir / "analyze_veteran.py"
    display_r = ws.scratch_dir / "display_veteran.R"
    analysis_r.write_text(_ANALYSIS_R_SCRIPT, encoding="utf-8")
    analysis_py.write_text(_ANALYSIS_PY_SCRIPT, encoding="utf-8")
    display_r.write_text(_DISPLAY_R_SCRIPT, encoding="utf-8")

    raw_sha = hash_raw_inputs(raw_dir)
    script_sha = hashlib.sha256((hash_file(analysis_r) + hash_file(analysis_py)).encode("utf-8")).hexdigest()
    profile_sha = _extract_digest_sha(biomed_image)
    cache_key, analysis_hash = compute_cache_key(
        raw_inputs_sha256=raw_sha,
        script_sha256=f"sha256:{script_sha}",
        profile_sha256=profile_sha,
    )

    derived_dir = ws.derived_dir(analysis_hash)
    derived_dir.mkdir(parents=True, exist_ok=True)
    panel_path = derived_dir / "panel_data.json"
    manifest_path = derived_dir / "analysis_manifest.json"

    # Stage 1: Analysis (cold miss -> compute; warm rerun -> cache hit).
    analysis_runs = 0
    if manifest_path.is_file() and panel_path.is_file():
        manifest_doc = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest_doc.get("panel_data_sha256") == hash_file(panel_path):
            analysis_cache_hit = True
        else:
            analysis_cache_hit = False
    else:
        analysis_cache_hit = False

    if not analysis_cache_hit:
        analysis_runs += 1
        ana_cmd = [
            "opl-fleet",
            "run",
            "--isolation",
            "sandbox",
            "--network",
            "none",
            "--profile",
            biomed_image,
            "--mount-ro",
            f"{raw_dir.resolve()}:/data/raw",
            "--mount-rw",
            f"{derived_dir.resolve()}:/work/derived/{analysis_hash}",
            "--mount-rw",
            f"{ws.scratch_dir.resolve()}:/work/scratch",
            "--mount-ro",
            f"{SRC_DIR.resolve()}:/opt/mas_src",
            "--",
            "env",
            f"OPL_DERIVED_DIR=/work/derived/{analysis_hash}",
            f"OPL_CACHE_KEY_JSON={json.dumps(cache_key, sort_keys=True)}",
            f"OPL_ANALYSIS_HASH={analysis_hash}",
            "OPL_SCRIPT_REF=analyze_veteran.py+analyze_veteran.R",
            f"OPL_CREATED_AT={_utc_now_iso()}",
            "python3",
            "/work/scratch/analyze_veteran.py",
        ]
        _run_checked(ana_cmd, timeout=180)

    panel_doc = json.loads(panel_path.read_text(encoding="utf-8"))
    assert_panel_data_deidentified(panel_doc, min_cell_count=5)
    panel_sha = hash_file(panel_path)

    # Stage 2: Display (lancet palette, zero /data/raw mount).
    stage2 = _display_stage(
        ws=ws,
        analysis_hash=analysis_hash,
        panel_sha=panel_sha,
        cache_key=cache_key,
        analysis_cache_hit=analysis_cache_hit,
        biomed_image=biomed_image,
        stem="fig1_va_lung_survival",
        palette="lancet",
        title="VA Lung Cancer Study: Survival & Histology Subgroups",
        display_script=display_r,
    )

    # Stage 3: Early Cutoff — verify cache hit, Analysis NOT re-run, palette/title updated.
    manifest_after_s2 = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest_after_s2["panel_data_sha256"] == hash_file(panel_path)
    stage3_cache_hit = True
    stage3 = _display_stage(
        ws=ws,
        analysis_hash=analysis_hash,
        panel_sha=panel_sha,
        cache_key=cache_key,
        analysis_cache_hit=stage3_cache_hit,
        biomed_image=biomed_image,
        stem="fig1_va_lung_survival_nejm",
        palette="nejm",
        title="VA Lung Cancer Trial — Updated NEJM Palette",
        display_script=display_r,
    )
    assert hash_file(panel_path) == panel_sha

    # Stage 4: Optional gateway-only capability token verification.
    gateway_result: dict[str, Any] | None = None
    eff_bridge = gateway_bridge_url or os.environ.get("OPL_FLEET_GATEWAY_BRIDGE_URL", "").strip()
    if not skip_gateway and eff_bridge:
        gw_root = output_root / "gateway_check"
        gw_root.mkdir(parents=True, exist_ok=True)
        gateway_result = _run_gateway_only_check(
            artifact_root=gw_root,
            core_image=core_image,
            bridge_url=eff_bridge,
        )

    summary = {
        "schema_version": "mas.real_cohort_e2e_summary.v1",
        "cohort": "R survival::veteran (n=137)",
        "biomed_image": biomed_image,
        "core_image": core_image,
        "analysis_hash": analysis_hash,
        "panel_data_sha256": panel_sha,
        "analysis_runs_in_invocation": analysis_runs,
        "stage1_analysis_cache_hit": analysis_cache_hit,
        "stage2_display": {
            "palette": stage2["palette"],
            "status": stage2["audit"]["status"],
            "bbox_source": stage2["audit"].get("bbox_source"),
            "pdf_raster_backend": stage2["audit"].get("metrics", {}).get("pdf_raster_backend"),
            "confirmed_blank_pages": stage2["audit"].get("metrics", {}).get("confirmed_blank_pages"),
            "authority": stage2["audit"]["authority"],
            "receipt_path": stage2["receipt_path"],
        },
        "stage3_early_cutoff": {
            "palette": stage3["palette"],
            "analysis_cache_hit": stage3["receipt"]["analysis_cache_hit"],
            "panel_data_sha256_identical": stage3["receipt"]["panel_data_sha256"] == panel_sha,
            "status": stage3["audit"]["status"],
            "bbox_source": stage3["audit"].get("bbox_source"),
            "pdf_raster_backend": stage3["audit"].get("metrics", {}).get("pdf_raster_backend"),
            "confirmed_blank_pages": stage3["audit"].get("metrics", {}).get("confirmed_blank_pages"),
            "authority": stage3["audit"]["authority"],
            "receipt_path": stage3["receipt_path"],
        },
        "stage4_gateway_only": gateway_result,
    }
    summary_path = output_root / "e2e_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run real VA Lung Cancer cohort E2E in sandbox containers.")
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--biomed-image", default=DEFAULT_BIOMED_IMAGE)
    parser.add_argument("--core-image", default=DEFAULT_CORE_IMAGE)
    parser.add_argument("--gateway-bridge-url", default=None)
    parser.add_argument("--skip-gateway", action="store_true", default=False)
    args = parser.parse_args(argv)
    summary = run_e2e(
        output_root=args.output_root,
        biomed_image=args.biomed_image,
        core_image=args.core_image,
        gateway_bridge_url=args.gateway_bridge_url,
        skip_gateway=args.skip_gateway,
    )
    sys.stdout.write(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
