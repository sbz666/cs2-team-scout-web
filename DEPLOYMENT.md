# PRO TACTICS 后端更新说明

## 本地

现有 AI Scout 工作目录与前端工作目录应位于同一父目录。使用现有 Python 环境，从前端目录启动研究服务。

```powershell
py -3.13 -m streamlit run pro_tactics_backend/pro_tactics_app.py --server.address 127.0.0.1 --server.port 8621 --server.headless true --server.maxUploadSize 700 --server.maxMessageSize 750
```

本地服务地址是 http://127.0.0.1:8621/。仓库中的 `development.flag` 启用本地文件上限。报告可通过分析服务下载为离线 HTML，也可以合并此前导出的研究 JSON。

## 获准正式更新后

1. 在现有后端仓库保存当前部署提交，保留原有解析模块、地图资源、许可和依赖。
2. 将后端 ZIP 作为更新覆盖现有仓库根目录的同名文件，保留原有 `web_app.py`、AI Scout 模块、`.streamlit` 配置、地图文件及已有版权说明。新 `deep.py` 只在 PRO TACTICS 调用时启用分阶段模式。
3. 在 `web_app.py` 的现有 Streamlit 配置前接入下列分支。保持同一个 Streamlit 服务和入口文件。

```python
if st.query_params.get("mode") == "pro-tactics":
    from pro_tactics_app import main as run_pro_tactics

    run_pro_tactics()
    st.stop()
```

4. 保持生产部署目录没有本地模式标记 `development.flag`。线上默认单份 150 MiB。只有在获得批准并对实际 Linux 资源完成逐档测试后，再用服务器环境变量 `CS2BZ_TACTICS_MAX_MIB` 调整到最多 512 MiB，上传框与服务端共用同一个上限。公开网页使用现有 Streamlit 地址的 `?mode=pro-tactics`。
5. 验证普通 Streamlit 地址与 PRO TACTICS 路由均可访问，再将新版前端 ZIP 上传现有 Cloudflare Pages 项目。复查上传、报告、下载和收藏。

比赛 Demo、个人报告、测试数据、缓存和文件备份属于本地资料。包内兼容现有地图目录，运行依赖由 requirements.txt 声明。回滚时恢复更新前 GitHub 提交，并在 Cloudflare Pages 恢复先前部署。
