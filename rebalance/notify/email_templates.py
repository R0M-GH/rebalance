"""HTML and plain-text email templates for notify reports."""

from __future__ import annotations

from typing import Any


def _fmt_pct(value: float | None, digits: int = 0) -> str:
    if value is None or value != value:
        return "—"
    return f"{value * 100:.{digits}f}%"


def _fmt_usd(value: float | None) -> str:
    if value is None or value != value:
        return "—"
    return f"${value:,.0f}"


def _fmt_num(value: float | None, digits: int = 2) -> str:
    if value is None or value != value:
        return "—"
    return f"{value:.{digits}f}"


def _regime_color(regime: str) -> str:
    return {"uptrend": "#16a34a", "downtrend": "#dc2626", "unknown": "#64748b"}.get(
        regime, "#64748b"
    )


def _action_style(action: str) -> tuple[str, str]:
    upper = action.upper()
    if upper.startswith("HOLD"):
        return "#0f766e", "#ecfdf5"
    if upper.startswith("ADD"):
        return "#1d4ed8", "#eff6ff"
    if upper.startswith("TRIM"):
        return "#b45309", "#fffbeb"
    return "#475569", "#f8fafc"


def format_email_subject(report: dict[str, Any]) -> str:
    action = str(report.get("recommended_action", "CHECK QLD"))
    return f"[Rebalance] {action}"


def format_email_plain(report: dict[str, Any], dashboard_url: str = "") -> str:
    """Plain-text fallback body."""
    lines = [
        f"Date: {report.get('as_of', 'unknown')}",
        f"Updated: {report.get('generated_at_utc', '')}",
        "",
        "━━━ ACTION ━━━",
        f"  {report.get('recommended_action', 'n/a')}",
        f"  {report.get('reasoning', '')}",
        "",
        "━━━ REGIME (QQQ MA200 gate) ━━━",
        f"  Regime:           {report.get('regime', 'unknown')}",
        f"  QQQ:              {_fmt_usd(report.get('qqq_price'))}",
        f"  QQQ MA200:        {_fmt_usd(report.get('qqq_ma200'))}",
        f"  QQQ vs MA200:     {_fmt_pct(report.get('qqq_vs_ma200'), 1)}",
        "",
        "━━━ VOLATILITY ━━━",
        f"  VIX:              {_fmt_num(report.get('vix'))}",
        f"  VIX z-score:      {_fmt_num(report.get('vix_zscore'))}",
        f"  Fear factor:      {_fmt_pct(report.get('fear_factor'))}",
        f"  Amplifier:        {_fmt_num(report.get('amplifier_factor'))}x",
        "",
        "━━━ QLD SLEEVE (25% bucket) ━━━",
        f"  Current sleeve:   {_fmt_pct(report.get('current_qld_pct'))} of bucket",
        f"  Target sleeve:    {_fmt_pct(report.get('target_qld_pct'))} of bucket",
        f"  Delta:            {_fmt_pct(report.get('position_delta_sleeve_pct'), 1)}",
        f"  Portfolio target: {_fmt_pct(report.get('target_portfolio_pct'))} of Roth",
        f"  Within deadband:  {'yes' if report.get('within_deadband') else 'no'} (8%)",
        "",
        "━━━ POSITIONS ━━━",
        f"  QLD value:        {_fmt_usd(report.get('qld_value_usd'))}",
        f"  Roth total:       {_fmt_usd(report.get('total_roth_value_usd'))}",
        f"  Sleeve bucket:    {_fmt_usd(report.get('sleeve_bucket_usd'))}",
        f"  Target QLD $:     {_fmt_usd(report.get('target_qld_usd'))}",
        f"  Est. trade:       {_fmt_usd(report.get('estimated_trade_usd'))}",
        "",
        "━━━ PARAMS ━━━",
    ]
    params = report.get("params_summary") or {}
    lines.extend(
        [
            f"  downtrend={params.get('downtrend_weight', 0):.0%}  "
            f"uptrend={params.get('uptrend_normal', 0):.0%}  "
            f"amp_max={params.get('vix_amplifier_max', 0):.2f}",
            f"  MA={params.get('ma_window')}  VIX z-window={params.get('vix_zscore_window')}  "
            f"z_buy={params.get('z_buy')}  z_sell={params.get('z_sell')}",
        ]
    )
    if dashboard_url:
        lines.extend(["", f"Dashboard: {dashboard_url}"])
    lines.extend(["", "Manual execution only — not auto-traded."])
    return "\n".join(lines)


def format_email_html(report: dict[str, Any], dashboard_url: str = "") -> str:
    """Mobile-friendly HTML email."""
    regime = str(report.get("regime", "unknown"))
    action = str(report.get("recommended_action", "CHECK"))
    action_color, action_bg = _action_style(action)
    regime_color = _regime_color(regime)

    dashboard_link = ""
    if dashboard_url:
        dashboard_link = f"""
        <tr><td style="padding:20px 24px 0;">
          <a href="{dashboard_url}" style="display:inline-block;background:#111827;color:#fff;
            text-decoration:none;padding:10px 18px;border-radius:8px;font-size:14px;">
            Open dashboard →
          </a>
        </td></tr>"""

    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"></head>
<body style="margin:0;padding:0;background:#f1f5f9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
<table width="100%" cellpadding="0" cellspacing="0" style="background:#f1f5f9;padding:24px 12px;">
<tr><td align="center">
<table width="100%" style="max-width:560px;background:#fff;border-radius:12px;overflow:hidden;
  box-shadow:0 1px 3px rgba(0,0,0,.08);">

  <tr><td style="background:#0f172a;color:#fff;padding:20px 24px;">
    <div style="font-size:12px;opacity:.75;letter-spacing:.05em;">REBALANCE · {report.get('as_of','')}</div>
    <div style="font-size:22px;font-weight:700;margin-top:6px;">{action}</div>
  </td></tr>

  <tr><td style="padding:16px 24px;background:{action_bg};border-bottom:1px solid #e2e8f0;">
    <div style="font-size:13px;color:{action_color};font-weight:600;">Reasoning</div>
    <div style="font-size:14px;color:#334155;margin-top:4px;line-height:1.5;">{report.get('reasoning','')}</div>
  </td></tr>

  <tr><td style="padding:20px 24px;">
    <table width="100%" cellpadding="0" cellspacing="0">
      <tr>
        <td width="50%" style="padding-right:8px;vertical-align:top;">
          <div style="font-size:11px;color:#64748b;text-transform:uppercase;letter-spacing:.04em;">Regime</div>
          <div style="font-size:18px;font-weight:700;color:{regime_color};margin-top:4px;text-transform:capitalize;">{regime}</div>
          <div style="font-size:13px;color:#475569;margin-top:8px;line-height:1.6;">
            QQQ {_fmt_usd(report.get('qqq_price'))}<br>
            MA200 {_fmt_usd(report.get('qqq_ma200'))}<br>
            vs MA {_fmt_pct(report.get('qqq_vs_ma200'), 1)}
          </div>
        </td>
        <td width="50%" style="padding-left:8px;vertical-align:top;">
          <div style="font-size:11px;color:#64748b;text-transform:uppercase;letter-spacing:.04em;">Volatility</div>
          <div style="font-size:18px;font-weight:700;color:#334155;margin-top:4px;">VIX {_fmt_num(report.get('vix'))}</div>
          <div style="font-size:13px;color:#475569;margin-top:8px;line-height:1.6;">
            z-score {_fmt_num(report.get('vix_zscore'))}<br>
            fear {_fmt_pct(report.get('fear_factor'))}<br>
            amp {_fmt_num(report.get('amplifier_factor'))}×
          </div>
        </td>
      </tr>
    </table>
  </td></tr>

  <tr><td style="padding:0 24px 20px;">
    <div style="background:#f8fafc;border-radius:8px;padding:16px;border:1px solid #e2e8f0;">
      <div style="font-size:11px;color:#64748b;text-transform:uppercase;letter-spacing:.04em;margin-bottom:10px;">
        QLD sleeve · 25% bucket
      </div>
      <table width="100%" cellpadding="0" cellspacing="0" style="font-size:14px;color:#334155;">
        <tr><td style="padding:4px 0;">Current</td><td align="right" style="font-weight:600;">{_fmt_pct(report.get('current_qld_pct'))}</td></tr>
        <tr><td style="padding:4px 0;">Target</td><td align="right" style="font-weight:600;color:#1d4ed8;">{_fmt_pct(report.get('target_qld_pct'))}</td></tr>
        <tr><td style="padding:4px 0;">Delta</td><td align="right">{_fmt_pct(report.get('position_delta_sleeve_pct'), 1)}</td></tr>
        <tr><td style="padding:4px 0;">Portfolio target</td><td align="right">{_fmt_pct(report.get('target_portfolio_pct'))}</td></tr>
        <tr><td colspan="2" style="border-top:1px solid #e2e8f0;padding-top:8px;margin-top:4px;"></td></tr>
        <tr><td style="padding:4px 0;">QLD value</td><td align="right">{_fmt_usd(report.get('qld_value_usd'))}</td></tr>
        <tr><td style="padding:4px 0;">Est. trade</td><td align="right" style="font-weight:600;">{_fmt_usd(report.get('estimated_trade_usd'))}</td></tr>
      </table>
    </div>
  </td></tr>

  {dashboard_link}

  <tr><td style="padding:12px 24px 20px;font-size:11px;color:#94a3b8;line-height:1.5;">
    Manual execution only · Updated {report.get('generated_at_utc', '')[:19]} UTC<br>
    Params: downtrend {_fmt_pct(report.get('params_summary', {}).get('downtrend_weight'))} ·
    uptrend {_fmt_pct(report.get('params_summary', {}).get('uptrend_normal'))} ·
    deadband 8%
  </td></tr>

</table>
</td></tr></table>
</body></html>"""
