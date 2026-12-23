# 全文页码映射

当前活动版本 `v3_s30_pages` 使用 P001–P019 共 462 页的原始逐页 JSON。6423 个子块（含 1810 个参考文献条目）、1372 个父块均有 PDF 页码。175 个子块跨页。3622 个可索引块的编号、索引文本和向量与 `v3_s30` 相同。映射覆盖率不能代表逐条人工核对的准确率。

## 数据约定

- 清理模块在 `Pxxx_clean.md` 同目录交付 `Pxxx_clean.pages.json`。文件保存论文编号、正文、PDF 与解析 JSON 的 SHA-256、页数、明确识别的印刷页、行内位置与未定位行。正文指纹按 UTF-8 和 LF 计算。
- `lines[].line` 为从 1 开始的 Markdown 行号。去除标题符和空白后，每个 `[end, page]` 覆盖上一个结束位置（首段从 0 开始）至 end 之前的字符。页码从 PDF 首页 1 起算。原始 JSON 的 `page_num` 从 0 开始。
- `Chunk.page` 为最小物理页。完整页集合在 `metadata.pdf_pages`，可不连续。仅在所有涉及页都有数字页脚时输出 `metadata.printed_pages`。引用将这些键放在顶层。图谱关系沿用独立证据来源，本次未改图数据库。
- 先在原始 HTML 表上定位，子分片继承原表范围。段落按真实字符区间定位，重叠句计入两块。父块合并所有子块的页集合。未定位的正文保留空值，涉及未知区间的父块也不推断。无独立映射时仍支持 Markdown 单独一行的 `<!-- page: 7 -->`。
- `page_methods` 中 exact 为原文命中，joined 为续文拼接，context 为重复内容结合上下文消歧，formatted 为格式归一后命中，anchors 为同一原始块的多个有序文本锚点，pdf_checked 为对照 PDF 后登记的区间，marker 为显式页标。19 行历史例外经 Agent 对照 PDF 后登记在上游 `04_清理程序/pdf_reviewed_spans.json`，受正文与 PDF 指纹约束。这些记录没有改变论文复核结论。

## 更新与验证

新增论文按清理复核流程交付，导入时将 Markdown 和同名页码文件一起放入 `data/raw`。如需从已有清理库恢复历史页码，在问答项目根目录运行下列命令。脚本核对已交付的正文，仅读取清理库。

```powershell
python ../语料清理与复核系统/04_清理程序/export_page_maps.py data/raw
python scripts/build_chunks.py --version v3_s30_pages --no-activate
python scripts/build_vector_index.py --version v3_s30_pages --reuse-vectors-from v3_s30
```

维护时应使用新的版本名，确认 `build_report.json` 中的 `page_unresolved`、`multi_page_children` 和重建结果，再将 `data/chunks/ACTIVE` 切换到已验收版本。只有原模型配置、块顺序、编号、正文和索引文本一致时才允许复用向量。新增或修改正文时省略 `--reuse-vectors-from` 并重新建索引。运行中的 Web 会话需重新加载运行时。

验收可运行 `python -m pytest tests/test_page_mapping.py`。上游在清理项目根目录运行 `python -B 04_清理程序/tests/acceptance.py`，使用临时副本演练清理、预审、工作台修改、撤销和正式交付。
