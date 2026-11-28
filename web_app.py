from __future__ import annotations

import json
import tempfile
import traceback
from pathlib import Path

import streamlit as st

from deep import read_deep, summaries
from team_report import (
    auto_group_team_across_matches,
    build_match_report,
    render_team_markdown,
)
from visual_report import generate_html_report

APP_DIR = Path(__file__).resolve().parent

st.set_page_config(
    page_title="CS2 Team Scout Pro · 在线 .dem 战术与 3D 沙盘解析",
    page_icon="🎯",
    layout="wide",
)


def _safe_filename(name: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in name)
    return cleaned[:60] or "scout_output"


def run_pipeline(uploaded_files: list, progress_bar, status_text):
    parsed_demos = []
    match_reports = []
    html_reports: dict[str, tuple[str, str]] = {}

    total = len(uploaded_files)
    with tempfile.TemporaryDirectory(prefix="cs2_scout_") as tmp_str:
        tmp_dir = Path(tmp_str)
        radar_cache_dir = tmp_dir / "radar_cache"
        radar_cache_dir.mkdir(parents=True, exist_ok=True)
        out_dir = tmp_dir / "reports"
        out_dir.mkdir(parents=True, exist_ok=True)

        for idx, up_file in enumerate(uploaded_files, start=1):
            safe_name = _safe_filename(Path(up_file.name).name)
            if not safe_name.lower().endswith(".dem"):
                safe_name = f"{safe_name}.dem"
            dem_path = tmp_dir / safe_name
            dem_path.write_bytes(up_file.getvalue())

            base_pct = (idx - 1) / max(total, 1)
            status_text.info(f"[{idx}/{total}] 正在深度解析 {up_file.name} ...")
            progress_bar.progress(min(base_pct + 0.15 / max(total, 1), 0.99))

            raw = read_deep(dem_path)
            parsed = summaries(raw)
            parsed["demo_file"] = up_file.name
            parsed_demos.append(parsed)

            mr = build_match_report(parsed)
            mr["demo_file"] = up_file.name
            match_reports.append(mr)

            status_text.info(f"[{idx}/{total}] 正在生成 {up_file.name} 可交互 3D 站位图...")
            html_path = out_dir / f"{Path(safe_name).stem}_3d.html"

            try:
                generate_html_report(
                    parsed,
                    html_path,
                    radar_path=None,
                )
            except TypeError:
                generate_html_report(parsed, html_path)

            if html_path.exists():
                html_str = html_path.read_text(encoding="utf-8", errors="ignore")
                html_reports[up_file.name] = (html_path.name, html_str)

            progress_bar.progress(min(idx / max(total, 1), 0.99))

        status_text.info("正在汇总多场录像战队侦察画像...")
        team_profiles = auto_group_team_across_matches(match_reports)
        progress_bar.progress(1.0)
        status_text.success(f"解析完成！共处理 {len(parsed_demos)} 份录像。")

    return {
        "parsed_demos": parsed_demos,
        "match_reports": match_reports,
        "team_profiles": team_profiles,
        "html_reports": html_reports,
    }


st.title("CS2 Team Scout Pro · 在线 .dem 战术分析与 3D 站位沙盘")
st.caption("上传一场或多场 CS2 `.dem` 录像，自动生成跨场战队侦察简报、JSON 数据与可交互 3D 回合站位图。")

with st.sidebar:
    st.header("1. 上传录像文件")
    uploaded_files = st.file_uploader(
        "选择 .dem 文件（支持多选）",
        type=["dem"],
        accept_multiple_files=True,
    )

    st.header("2. 简报设置")
    lang = st.selectbox(
        "侦察简报语言",
        options=["zh", "en"],
        format_func=lambda x: "简体中文 (zh)" if x == "zh" else "English (en)",
        index=0,
    )

    run_clicked = st.button(
        "开始解析录像",
        type="primary",
        use_container_width=True,
        disabled=not uploaded_files,
    )

    st.divider()
    st.markdown(
        "**使用提示**\n"
        "- 录像在云端临时目录处理，建议单次上传 1~3 场以避免超时。\n"
        "- 生成的 3D 网页报告支持拖拽旋转与视角切换。"
    )

if "scout_result" not in st.session_state:
    st.session_state["scout_result"] = None

if run_clicked and uploaded_files:
    prog = st.progress(0.0)
    stat = st.empty()
    try:
        st.session_state["scout_result"] = run_pipeline(uploaded_files, prog, stat)
    except Exception:
        stat.error("解析过程中出现错误，请检查录像完整性或模块依赖：")
        st.code(traceback.format_exc(), language="python")

result = st.session_state.get("scout_result")

if not result:
    st.info("请在左侧上传一个或多个 `.dem` 文件，然后点击 **「开始解析录像」**。")
    st.stop()

team_profiles = result["team_profiles"]
html_reports = result["html_reports"]
parsed_demos = result["parsed_demos"]

tab_brief, tab_3d, tab_raw = st.tabs(["📋 战队战术简报", "🧊 3D 站位沙盘", "📦 原始数据导出"])

with tab_brief:
    if not team_profiles:
        st.warning("未能从录像中提取出战队画像。")
    else:
        labels = [
            f"{p.get('team_name', 'Unknown')} ({len(p.get('demos_included', []))} 场 · {p.get('map_name', '')})"
            for p in team_profiles
        ]
        selected_idx = st.selectbox(
            "选择要查看的战队画像",
            options=list(range(len(team_profiles))),
            format_func=lambda i: labels[i],
        )
        chosen_profile = team_profiles[selected_idx]
        md_text = render_team_markdown(chosen_profile, lang=lang)

        st.download_button(
            label="下载当前战队侦察简报 (.md)",
            data=md_text.encode("utf-8"),
            file_name=f"Scout_{_safe_filename(chosen_profile.get('team_name', 'team'))}_{lang}.md",
            mime="text/markdown",
        )
        st.markdown(md_text)

with tab_3d:
    if not html_reports:
        st.warning("当前未生成 3D HTML 报告，请检查 `visual_report.py` 是否正常输出 HTML。")
    else:
        demo_names = list(html_reports.keys())
        selected_demo = st.selectbox("选择录像查看 3D 沙盘", options=demo_names)
        out_name, html_content = html_reports[selected_demo]

        st.download_button(
            label=f"下载独立 3D 报告 ({out_name})",
            data=html_content.encode("utf-8"),
            file_name=out_name,
            mime="text/html",
        )
        st.components.v1.html(html_content, height=760, scrolling=True)

with tab_raw:
    st.write(f"已解析录像数：**{len(parsed_demos)}**")
    export_obj = {
        "demos": parsed_demos,
        "team_profiles": team_profiles,
    }
    st.download_button(
        label="下载完整解析结果 (.json)",
        data=json.dumps(export_obj, ensure_ascii=False, indent=2).encode("utf-8"),
        file_name="cs2_scout_result.json",
        mime="application/json",
    )
