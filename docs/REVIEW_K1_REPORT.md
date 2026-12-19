# K1 全量验收报告（REVIEW_K1_REPORT）

## 1. 验收范围、时间、分支、HEAD 及输入版本

- 验收时间（Asia/Shanghai）：2026-12-19T01:37:57.192409+08:00
- Git 分支：opt/phase-k1
- HEAD：73239997e82b63232aeea961956dba3b1af5ee8c
- 项目：D:/毕设/Literature_QA_System
- 范围：B0+B1+B2(W1-W4) 共40批次、552唯一review_key；方案A（无resolved_fix）
- decisions JSON SHA-256：ddf06f7ff41d39ddbe9dfbd32eac3e03fc3640667114cfb596afb0b6cbceeab2
- decisions MD SHA-256：a2557943f08c51a0fd16e72b5bc8427bdd7be544730e4a4a7ae1f54e87c00740
- worksheets manifest SHA-256：f4cb13167ab1488b9ef252fdef95d5ed7edb1fa48343ff5d4d108ed25db74371
- 本轮只写本报告；未修改工作表、建议、decisions、shadow。

## 2. 验收方法与实际证据范围

- 按manifest展开40工作表；40 JSONL+40 summary对账；decisions逐key；shadow 20项SHA-256；s32 MD5核P001-P003；投影71确认CITES。
- B2细类：metadata.code/kind/citation字段；建议JSONL的confidence/reason映射到decisions的suggestion_*。
- 上轮隔离目录：C:\Users\Administrator\AppData\Local\Temp\k1_w4_d2r_20261218_235332（存在；非W4裁决0变更；W4仅人工五字段变化）。

## 3. B0/B1/B2 批次统计

| 批次类型 | 批次数 | 条目 | CONFIRMED | REJECTED | HOLD | pending |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| focus (B0) | 1 | 7 | 7 | 0 | 0 | 0 |
| candidate (B1) | 10 | 66 | 64 | 2 | 0 | 0 |
| review_item (B2) | 29 | 479 | 271 | 208 | 0 | 0 |
| **合计** | **40** | **552** | **342** | **210** | **0** | **0 |
- B0建议REJECT但人工CONFIRMED（7）：relation:P002_R025, relation:P002_R034, relation:P002_R042, relation:P002_R043, relation:P002_R050, relation:P002_R051, relation:P002_R071
- 全部join_status=ok；missing_suggestion各分组为空。

## 4. W1–W4 逐波统计

| 波次 | 论文 | 条目 | KEEP | FIX | REJECTED |
| --- | --- | ---: | ---: | ---: | ---: |
| W1 | P001–P005 | 107 | 30 | 52 | 25 |
| W2 | P006–P009 | 124 | 23 | 37 | 64 |
| W3 | P010–P015 | 126 | 23 | 52 | 51 |
| W4 | P016–P019 | 122 | 41 | 13 | 68 |

## 5. 按19篇论文的复核结果

| paper_id | CONFIRMED | REJECTED |
| --- | ---: | ---: |
| P001 | 1 | 0 |
| P002 | 24 | 3 |
| P003 | 22 | 18 |
| P004 | 34 | 1 |
| P005 | 19 | 3 |
| P006 | 22 | 20 |
| P007 | 24 | 14 |
| P008 | 20 | 27 |
| P009 | 11 | 3 |
| P010 | 15 | 41 |
| P011 | 11 | 0 |
| P012 | 13 | 0 |
| P013 | 13 | 6 |
| P014 | 13 | 3 |
| P015 | 13 | 1 |
| P016 | 17 | 7 |
| P017 | 39 | 47 |
| P018 | 17 | 4 |
| P019 | 14 | 12 |

## 6. 按七种B2问题类型的统计

| 问题类型 | 总数 | KEEP | FIX | REJECTED |
| --- | ---: | ---: | ---: | ---: |
| category_missing | 252 | 112 | 140 | 0 |
| self_named_entities | 18 | 4 | 14 | 0 |
| unmapped_method | 1 | 1 | 0 | 0 |
| ref_entry_uncited | 124 | 0 | 0 | 124 |
| author_year_no_ref | 64 | 0 | 0 | 64 |
| numeric_no_ref | 18 | 0 | 0 | 18 |
| numeric_multiple_problems | 2 | 0 | 0 | 2 |
| **合计** | **479** | **117** | **154** | **208** |
说明：顶层issue_type为schema_issue=271、citation_matching=208；上表细类由metadata还原。

## 7. AI建议覆盖率与独立复核对照

- 建议JSONL 40；summary.md 40；覆盖552/552。
- 建议文件无人工字段；工作表AI字段保持null。
- B0七条建议REJECT但人工CONFIRMED，证明人工独立。

## 8. KEEP / FIX / REJECTED / HOLD / pending

- CONFIRMED=342（关系级71 + B2 271）
- B2 KEEP=117；B2 FIX=154；引用告警REJECTED=208
- 关系级REJECTED=2（P017_R026、P017_R034）；全库REJECTED=210
- HOLD=0；pending=0
- 关系级非空resolved_target=52；B2 resolved_target全null；无resolved_fix

## 9. 52条resolved_target修正情况

- 确认CITES=71；target_resolved true/false = 52/19
- 来源论文10篇；端点81；按来源：{'P002': 7, 'P004': 9, 'P005': 2, 'P006': 3, 'P007': 2, 'P008': 12, 'P010': 3, 'P016': 4, 'P017': 24, 'P018': 5}
- 完整对照见附录A。

## 10. 154条FIX清单

- 分类FIX=140；命名FIX=14
- 分类取值均落在METHOD_CATEGORIES：Retrieval_Model, Retrieval_Algorithm, Language_Model, Training_Strategy, Loss_Function, Data_Preprocessing, Index_Tool, Fusion_Method, System_Architecture, Other
- FIX尚未应用到shadow或curated实体（方案A：只记录human_note，fix_applied=false）。
- 原文见附录B。

## 11. 210条REJECTED清单

- 关系级2 + 引用告警208 = 210
- 引用告警分型：{'author_year_no_ref': 64, 'numeric_no_ref': 18, 'ref_entry_uncited': 124, 'numeric_multiple_problems': 2}
- 理由原文见附录C。

## 12. HOLD / pending / 缺建议 / join异常

- HOLD：无；pending：无；缺建议：无；join异常：无

## 13. shadow及输入文件哈希检查

- shadow实体=2059；关系=1916；类型={'PROPOSES': 19, 'USES': 243, 'CITES': 1654}
- manifest.shadow_files：20/20
- 磁盘19×auto+report：20/20
- manifest.inputs：4/4
- 历史MD5 P001-P003：3/3
- 未留历史哈希的其他目录：不宣称字节级历史一致。

## 14. 旧裁决保护及W4交接复核

- relation:P017_R026 / relation:P017_R034 = REJECTED
- P008 part01 SHA-256=788a1dbed51b51c338de4be0b967a71f44833747e3ff16aaf5da832ab5e19160
- W3补丁五条备注仍在；P015_REV002脚注标记：True
- 上轮隔离备份：非W4裁决0变更；W4七表仅人工五字段差异。

## 15. 208条引用匹配告警分析（四层证据）

> 仅针对进入B2的208条citation_matching（全部REJECTED）。不能当作全体引用抽取准确率/召回率。驳回不等于已补建CITES边。

### 15.1 PDF能够直接确认的事实

- 被标未引用的条目多数可在正文或表格References列找到对应引用。
- P017大量告警对应表格References列编号；P019 Banerjee/Lan/Ma/Zhu约在p.5-6表格被引；P008 Table1 References列数字编号。
- 部分告警误把日期、示例、模型版本、数学区间、脚注当引用。

### 15.2 抽取数据能够直接观察到的异常

- P017参考文献[16]/[28]粘连；[84]在当前chunks缺失而PDF可见。
- P019 Bordes 2013被拆成两个reference_entry；正文数字引用可能被美元符号包裹。

### 15.3 现有源码可以确认的程序机制

- src/extraction/cites_channel.py：build_cites主要扫描paragraph/table_caption/figure_caption，zone非references；block_type=table单元格不扫描。
- NUMBER_PREFIX只读条目开头[n]；姓名匹配仅唯一命中建边。
- 相关：references_parser.py、shadow_cites_audit.py。

### 15.4 尚不能复现或证实的推测

- 旧备注将错误年份归因arXiv；当前parse_reference对P006/P007未能复现1911/1907/1909/1910。
- P017[6]/[213]与P018[5]/[10]：当前块既有正文标记也有开头编号，现有规则仍不能解释这些numeric_no_ref。
- 以上保持未证实推测。

## 16. Curated v1预期范围及已知限制

- 仅投影关系级CONFIRMED的CITES及端点：71边、81 Paper、10来源。
- 不含USES/PROPOSES；不因驳回告警补边；B2不写图谱关系。
- 154 FIX只进resolutions，不改方法实体；252类别对象不在81端点内可追溯。
- P007_CITED002与P008_CITED011同名不同ID保留。不宣称Neo4j接入或KG_READY。

## 17. F阶段准入结论

- 门禁满足：552唯一key、pending=0、建议完整、裁决合法、确认关系可追溯、FIX有说明、shadow完整。
- 输入指纹冻结于第18节与临时freeze_hashes.json。

**结论：PASS_READY_FOR_F**

## 18. 输入文件路径和SHA-256完整清单

### 18.1 核心输入

- storage/logs/review_decisions_v1.json：ddf06f7ff41d39ddbe9dfbd32eac3e03fc3640667114cfb596afb0b6cbceeab2
- storage/logs/review_decisions_v1.md：a2557943f08c51a0fd16e72b5bc8427bdd7be544730e4a4a7ae1f54e87c00740
- storage/logs/review_worksheets/manifest.json：f4cb13167ab1488b9ef252fdef95d5ed7edb1fa48343ff5d4d108ed25db74371
- scripts/merge_review_decisions.py：180fd6fe6b164acbd5b77ebbe8cb809bc5e14dfae0b74be4dbfa5f5b20473a1e

### 18.2 工作表（40）

- P002_focus.json（P002_focus, n=7）：8de5035914fcd46b66b321e3e5bcc5c47bec4aa915c22aac6a6239e3d7103fc0
- candidates_P004_part01.json（candidates_P004_part01, n=9）：0b639b05066d344844f890a937ba08c9f8ff59d6bba70ea9e1edbe52aa1a6e53
- candidates_P005_part01.json（candidates_P005_part01, n=2）：aaac320b66b9aad8f42dc594e080d46fdbd6da0fb9de49ae28f25a440edf83f7
- candidates_P006_part01.json（candidates_P006_part01, n=3）：7f8304fe8673b2d3b6720fd41d1daa4d5030464b9203795c95a21e753abe09be
- candidates_P007_part01.json（candidates_P007_part01, n=2）：929db26b845defec7cb735e156190e935679d32ee22f8b7e315bcf69c72c5a43
- candidates_P008_part01.json（candidates_P008_part01, n=12）：849e23325bc07084c3257352d38725311d12c83de8aae94d29f9adb130cb2949
- candidates_P010_part01.json（candidates_P010_part01, n=3）：de8a2c6b0df509b35368e4da2a6796761d6a71d88acf55ce03aa716df02ee4d4
- candidates_P016_part01.json（candidates_P016_part01, n=4）：aca12a9a457b9278460277304bb09b6e0ae4694c8749e65ff964e16d021201f9
- candidates_P017_part01.json（candidates_P017_part01, n=15）：00a6e726ec56ff37be8432a812fe9e5458d87abf215b39421dfaa21528a84ac0
- candidates_P017_part02.json（candidates_P017_part02, n=11）：5d0a8c431c5253766355ab9b827f2ffbab761a251ba8e1ee34f8fdf98d22c1a8
- candidates_P018_part01.json（candidates_P018_part01, n=5）：082acac68048cbf787ba87b2340cdb5384ff42b9786f4777f16480aab8da99de
- reviewitems_P001_part01.json（reviewitems_P001_part01, n=1）：c7f719968c13cc6d8772842a8d12c094e24a85f764b986d8b05ec2e383c0736f
- reviewitems_P002_part01.json（reviewitems_P002_part01, n=20）：31b637f4143e43ad644ddfcd79a20194481a197df1e51479e0c59eef588ffef5
- reviewitems_P003_part01.json（reviewitems_P003_part01, n=20）：a38a0e945ff34cf5e24322940ebe11a23eb50e2b2efdfbee1ac9083b4cdf6850
- reviewitems_P003_part02.json（reviewitems_P003_part02, n=20）：16cd0d49e9c684a5f66259470156177a41a1dcdd630525ba5cff8974f09a6de2
- reviewitems_P004_part01.json（reviewitems_P004_part01, n=20）：0c7a2f7b2bdef28f4a63852d9638d7945589a954ba87403709d5b073dc316247
- reviewitems_P004_part02.json（reviewitems_P004_part02, n=6）：c0bc56127869b2b05ec88e93a30ca08e9e3dafe07fcbf65c41a2ef9e7659ea50
- reviewitems_P005_part01.json（reviewitems_P005_part01, n=20）：74163f111501444cd9f6ca008bf42abf78885e4f06679b6e6ff15d1752a8eda5
- reviewitems_P006_part01.json（reviewitems_P006_part01, n=20）：16a7e8a2d747a01affe79f7837f5e8fd247a84ab89e526efcccc51d206aa61ca
- reviewitems_P006_part02.json（reviewitems_P006_part02, n=19）：44c93206e9605719c567c7cfc46172d382f0f2d5c03a0b21713a1e26ca388888
- reviewitems_P007_part01.json（reviewitems_P007_part01, n=20）：7908f9fda3446a819d36882f5740610b60872ddcdfd9c7b7a0eebed297d429c5
- reviewitems_P007_part02.json（reviewitems_P007_part02, n=16）：b87f6f0ca0ab596aef6c90a96272c19837a3f92aeaaad065fa210067d993a62d
- reviewitems_P008_part01.json（reviewitems_P008_part01, n=20）：788a1dbed51b51c338de4be0b967a71f44833747e3ff16aaf5da832ab5e19160
- reviewitems_P008_part02.json（reviewitems_P008_part02, n=15）：f943f2f53f4072d366e552dba3786deead59f61bbeafaf57a151e7a191c6af58
- reviewitems_P009_part01.json（reviewitems_P009_part01, n=14）：fab110d542249f5df4fd30a4af3a00e507a392e782b969d5f94d001117940723
- reviewitems_P010_part01.json（reviewitems_P010_part01, n=20）：a1a5970d1a51957e7356e893984e42efd26acbc59c0fd125794ae01fb11028bb
- reviewitems_P010_part02.json（reviewitems_P010_part02, n=20）：2abf6c64fcd6faedb1a47b6aff677e22de3c3a8894fe904df684ba7f153b0054
- reviewitems_P010_part03.json（reviewitems_P010_part03, n=13）：c026cff2e7a1ca23c0bb25e445d6472fede47e58a19887ed6fd352d5f156eec7
- reviewitems_P011_part01.json（reviewitems_P011_part01, n=11）：4fd8a7b1c55a09e604e333abf0e658cc49f26d38e0837796e4d8d0f3ef2089ab
- reviewitems_P012_part01.json（reviewitems_P012_part01, n=13）：4d833e4853492558295a30cc2091d7b1ba06dd6b1ee191918153f4b21d4e7ea2
- reviewitems_P013_part01.json（reviewitems_P013_part01, n=19）：9a58b779d24d79dbb140ae498e9d502bd3bbf5946509691af517079c70500ada
- reviewitems_P014_part01.json（reviewitems_P014_part01, n=16）：4bf5b083fe8e0e0d32d6e24358862992e50bc4c8ca581d6293f44895f8918440
- reviewitems_P015_part01.json（reviewitems_P015_part01, n=14）：ab167f677f2ef162e6cbf83236469422567d83073a273eabc4f99192d593c578
- reviewitems_P016_part01.json（reviewitems_P016_part01, n=20）：1d8f7445e4a13ef08a55580a55b24e597c53c79f8172fbf00bb778f0845a5c65
- reviewitems_P017_part01.json（reviewitems_P017_part01, n=20）：6575288f4d643e7a59463e389711e6788df9e37a9422bb23607f8a451665df5b
- reviewitems_P017_part02.json（reviewitems_P017_part02, n=20）：97c17bf587bf0130c1a13316f23bf328bb72921d7a619d9226b23892584d92e7
- reviewitems_P017_part03.json（reviewitems_P017_part03, n=20）：af9d8f493a054ed1e419bc16078dcad1c9f7ac0f753c642419e208d9fa9ba993
- reviewitems_P018_part01.json（reviewitems_P018_part01, n=16）：bf07f3a727a5793808e40c3376191c732ea17fdf71c41ca46d79b4d05e48bd2c
- reviewitems_P019_part01.json（reviewitems_P019_part01, n=20）：8101dc6cc67b88dcc1f5b324ac636bd1780b39a41c44322b92f2f20f879ae230
- reviewitems_P019_part02.json（reviewitems_P019_part02, n=6）：46726404531f0635d5c863f16826944a6e3affa11e367bf4e341160cdfaa6332

### 18.3 shadow（20）

- data/graph/v2/_shadow/P001_auto.json：e1dfa9b00752a5c19feaafa34998acfcd45a15c80065acd1b373247351b1bafe（157604 bytes）
- data/graph/v2/_shadow/P002_auto.json：d6d15ef261f9c8f4cfbcb3f421c2a6d37fd141b30950d4ece87a5a65399f04c2（244536 bytes）
- data/graph/v2/_shadow/P003_auto.json：3f916c9539a9ebb2aaad9335049d0582eea63aeba22392308ec20bbe93dfd110（259534 bytes）
- data/graph/v2/_shadow/P004_auto.json：e720196c70d91b0e56eeaaf2f63905ec75651eb57e389322516ea7fa1efcdb61（364808 bytes）
- data/graph/v2/_shadow/P005_auto.json：f670ca97dd700aea48badd707d3f9b3ec03bda4ef12439b0d21eda3a5036a1ad（183646 bytes）
- data/graph/v2/_shadow/P006_auto.json：8fdf8a826617807d3df329be30cb5259e07b94991166be9fcc82eb2269101b11（153955 bytes）
- data/graph/v2/_shadow/P007_auto.json：67ec53290d124c81ecef183b6e0e1007b45d5a5f0e587efd1d4f27ca07b00ab4（208236 bytes）
- data/graph/v2/_shadow/P008_auto.json：b232ecf4c86bb87a3a79fc60879efa09bd2907eeb14b45af0bb1aef482d51fe5（1618222 bytes）
- data/graph/v2/_shadow/P009_auto.json：7c13bb0e7fa336c5a91c0bb5540c9545e03d908590530e9c26e24e8f80182d79（122028 bytes）
- data/graph/v2/_shadow/P010_auto.json：c791a58dedfa4c5ca7e86784fc151b872f4944a6e641e8309cfb171657a0bdea（263709 bytes）
- data/graph/v2/_shadow/P011_auto.json：e16d56d9e041cab8162bb9b43d11d99a4d67accd9a73898a246aa06cd5f1674a（186426 bytes）
- data/graph/v2/_shadow/P012_auto.json：c6206e3a4a97b13c858f5e880b37929ed52e59852dd62d8f0ce2c074393755d6（207700 bytes）
- data/graph/v2/_shadow/P013_auto.json：d65ba10060d58c828538535b90111d821f7c0c3cf510985d596877f8026fca2a（162661 bytes）
- data/graph/v2/_shadow/P014_auto.json：c38278a5c14a95c45994607280592e84c443c0e39997d85e07439b85164ea33b（170613 bytes）
- data/graph/v2/_shadow/P015_auto.json：3d9b266e66122ca7de27519af860c1d10bb8badde20ac58db36302fe84bf5b77（153542 bytes）
- data/graph/v2/_shadow/P016_auto.json：7ccd80b815ad7e9490d4522507f8507fc0b89edc58461405f03a577a73d04b78（214208 bytes）
- data/graph/v2/_shadow/P017_auto.json：475c9c1fc2aad929653d0088e1c947f99f4041b7c03c4c83f2a1e0876ca85978（666594 bytes）
- data/graph/v2/_shadow/P018_auto.json：45a77cd143e3e18a3038746ac0f1e3d56020b87155eafe8adf005edf99828301（135476 bytes）
- data/graph/v2/_shadow/P019_auto.json：6b155d6353abeb27afd0754c6ea3e71e99ed9668d8cd8730b77a1b030f9c95f1（184150 bytes）
- data/graph/v2/_shadow/shadow_report.json：97fa850b3ad4ec993e04153eb6d16c5ffda5071d7651531b2e966b38e974a728（6058 bytes）

### 18.4 manifest.inputs

- storage/logs/shadow_cites_review_p001_p003.json: 1850b8a9eea70999ab321719530411ecfefdb01931f18e5c1ec47103158a4589 ok=True
- storage/logs/shadow_graph_pilot_review_checklist.json: 4b3c69d9f617467d5547388b3323cf78aa14fd891f10424c5307c5c400a5ffc0 ok=True
- storage/logs/shadow_review_items_reconciliation.json: e6b2e6239427a262aaf79a58c83c8f359b87922d74f2ed5c91559357e462cce8 ok=True
- storage/logs/s32_shadow_md5_before.txt: a7ee2cb2f6cf089869bf6258bf45e4c7949e769c9d403db72179328528a76de0 ok=True

### 18.5 历史MD5（P001-P003）

- P001_auto.json: d98f45c237b56fc964167f1aff822874 ok=True
- P002_auto.json: 490a204792cd2d0e9e0fa2e5e78fb1e1 ok=True
- P003_auto.json: 6dc6918c7572a7dd9ab2649aa3823aa7 ok=True

## 19. 需要后续同步的文档（本轮不改）

- docs/UNIMPLEMENTED.md
  - 第10行：称正式复核图谱尚未形成可导入人工复核版本——F后应改为已有curated/v1引用子图，但仍未接入Neo4j。
  - 第26行：扩充人工复核图谱并接入Neo4j——文件层已具备，接入仍属G。

## 附录 A. 71条确认关系与resolved_target

| review_key | paper_id | relation_id | target_id | target_resolved | name |
| --- | --- | --- | --- | --- | --- |
| relation:P002_R025 | P002 | P002_R025 | P002_CITED010 | True | SearchQA: A New Q&A Dataset Augmented with Context from a Search Engine |
| relation:P002_R034 | P002 | P002_R034 | P002_CITED019 | True | Generating sentences by editing prototypes |
| relation:P002_R042 | P002 | P002_R042 | P002_CITED028 | True | Adam: A method for stochastic optimization |
| relation:P002_R043 | P002 | P002_R043 | P002_CITED029 | True | Natural Questions: a Benchmark for Question Answering Research |
| relation:P002_R050 | P002 | P002_R050 | P002_CITED036 | True | Generating wikipedia by summarizing long sequences |
| relation:P002_R051 | P002 | P002_R051 | P002_CITED037 | True | Efficient and robust approximate nearest neighbor search using hierarchical navigable small world graphs |
| relation:P002_R071 | P002 | P002_R071 | P002_CITED057 | True | Avoiding catastrophic forgetting in mitigating model biases in sentence-pair classification with elastic weight consolidation |
| relation:P004_R036 | P004 | P004_R036 | P004_CITED012 | True | Journey to the center of the knowledge neurons: Discoveries of language-independent knowledge neurons and degenerate knowledge neurons |
| relation:P004_R049 | P004 | P004_R049 | P004_CITED025 | False | Google and the mind |
| relation:P004_R068 | P004 | P004_R068 | P004_CITED044 | True | Hopretriever: Retrieve hops over wikipedia to answer complex questions |
| relation:P004_R079 | P004 | P004_R079 | P004_CITED055 | False | GPT-3.5 Turbo, 2024 |
| relation:P004_R080 | P004 | P004_R080 | P004_CITED056 | True | Unifying large language models and knowledge graphs: A roadmap |
| relation:P004_R090 | P004 | P004_R090 | P004_CITED066 | True | In-context retrieval-augmented language models |
| relation:P004_R092 | P004 | P004_R092 | P004_CITED068 | True | Gemini 1.5: Unlocking multimodal understanding across millions of tokens of context |
| relation:P004_R101 | P004 | P004_R101 | P004_CITED077 | True | MuSiQue: Multihop questions via single-hop question composition |
| relation:P004_R122 | P004 | P004_R122 | P004_CITED098 | True | A survey on neural open information extraction: Current status and future directions |
| relation:P005_R029 | P005 | P005_R029 | P005_CITED013 | False | Re2G: Retrieve, rerank, generate |
| relation:P005_R031 | P005 | P005_R031 | P005_CITED015 | False | LightRAG: Simple and fast retrieval-augmented generation |
| relation:P006_R029 | P006 | P006_R029 | P006_CITED014 | True | Skip-thought vectors |
| relation:P006_R036 | P006 | P006_R036 | P006_CITED026 | True | Deep contextualized word representations |
| relation:P006_R037 | P006 | P006_R037 | P006_CITED027 | True | Knowledge enhanced contextual word representations |
| relation:P007_R023 | P007 | P007_R023 | P007_CITED002 | False | Retrieval-based language models and applications |
| relation:P007_R039 | P007 | P007_R039 | P007_CITED019 | True | Natural questions: A benchmark for question answering research |
| relation:P008_R018 | P008 | P008_R018 | P008_CITED011 | False | Retrieval-based language models and applications |
| relation:P008_R023 | P008 | P008_R023 | P008_CITED016 | False | Hypergraph convolution and hypergraph attention |
| relation:P008_R040 | P008 | P008_R040 | P008_CITED033 | False | Random geometric graphs, 2005 |
| relation:P008_R055 | P008 | P008_R055 | P008_CITED049 | False | Llaga: Large language and graph assistant |
| relation:P008_R138 | P008 | P008_R138 | P008_CITED137 | True | Lightrag: Simple and fast retrieval-augmented generation |
| relation:P008_R250 | P008 | P008_R250 | P008_CITED253 | False | LlamaIndex, 11 2022 |
| relation:P008_R266 | P008 | P008_R266 | P008_CITED269 | True | Pubmed and beyond: a survey of web tools for searching biomedical literature |
| relation:P008_R299 | P008 | P008_R299 | P008_CITED303 | False | Named entity recognition and relation extraction: State-of-the-art |
| relation:P008_R300 | P008 | P008_R300 | P008_CITED304 | True | Networks |
| relation:P008_R323 | P008 | P008_R323 | P008_CITED328 | False | Conformal language modeling, 2024 |
| relation:P008_R483 | P008 | P008_R483 | P008_CITED495 | True | Benchmarking llms via uncertainty quantification |
| relation:P008_R505 | P008 | P008_R505 | P008_CITED519 | True | Contrastive hierarchical discourse graph for scientific document summarization |
| relation:P010_R048 | P010 | P010_R048 | P010_CITED053 | False | Jurassic-1: Technical details and evaluation |
| relation:P010_R060 | P010 | P010_R060 | P010_CITED070 | True | Okapi at TREC-3 |
| relation:P010_R070 | P010 | P010_R070 | P010_CITED084 | True | Matching networks for one shot learning |
| relation:P016_R021 | P016 | P016_R021 | P016_CITED009 | False | Spectral Filters, Dark Signals, and Attention Sinks |
| relation:P016_R027 | P016 | P016_R027 | P016_CITED017 | False | Exploring network structure, dynamics, and function using NetworkX |
| relation:P016_R032 | P016 | P016_R032 | P016_CITED022 | True | Mistral 7B |
| relation:P016_R045 | P016 | P016_R045 | P016_CITED036 | False | In-context Learning and Induction Heads |
| relation:P017_R030 | P017 | P017_R030 | P017_CITED021 | False | Wikipedia, the free encyclopedia |
| relation:P017_R031 | P017 | P017_R031 | P017_CITED022 | True | Language models are few-shot learners |
| relation:P017_R042 | P017 | P017_R042 | P017_CITED037 | True | EWEK-QA: Enhanced web and efficient knowledge graph retrieval for citation-based question answering systems |
| relation:P017_R073 | P017 | P017_R073 | P017_CITED069 | True | Hipporag: Neurobiologically inspired long-term memory for large language models |
| relation:P017_R074 | P017 | P017_R074 | P017_CITED070 | True | A survey on large language models: Applications, challenges, limitations, and practical usage |
| relation:P017_R079 | P017 | P017_R079 | P017_CITED075 | True | G-retriever: Retrieval-augmented generation for textual graph understanding and question answering |
| relation:P017_R090 | P017 | P017_R090 | P017_CITED088 | True | Kg-agent: An efficient autonomous agent framework for complex reasoning over knowledge graph |
| relation:P017_R091 | P017 | P017_R091 | P017_CITED089 | True | Unikgqa: Unified retrieval and reasoning for solving multi-hop question answering over knowledge graph |
| relation:P017_R095 | P017 | P017_R095 | P017_CITED094 | True | Active retrieval augmented generation |
| relation:P017_R097 | P017 | P017_R097 | P017_CITED096 | True | Graph chain-of-thought: Augmenting large language models by reasoning on graphs |
| relation:P017_R102 | P017 | P017_R102 | P017_CITED102 | True | KG-GPT: A general framework for reasoning on knowledge graphs using large language models |
| relation:P017_R104 | P017 | P017_R104 | P017_CITED106 | True | Query graph generation for answering multi-hop complex questions from knowledge bases |
| relation:P017_R108 | P017 | P017_R108 | P017_CITED110 | True | Dalk: Dynamic co-augmentation of llms and kg to answer alzheimer's disease questions with scientific literature |
| relation:P017_R120 | P017 | P017_R120 | P017_CITED127 | True | Improving complex knowledge base question answering with relation-aware subgraph retrieval and reasoning network |
| relation:P017_R131 | P017 | P017_R131 | P017_CITED142 | True | Foundation and large language models: fundamentals, challenges, opportunities, and social impacts |
| relation:P017_R132 | P017 | P017_R132 | P017_CITED143 | True | A comprehensive overview of large language models |
| relation:P017_R135 | P017 | P017_R135 | P017_CITED147 | False | Gpt-4 technical report, 2024 |
| relation:P017_R138 | P017 | P017_R138 | P017_CITED150 | True | Large language models and knowledge graphs: Opportunities and challenges |
| relation:P017_R143 | P017 | P017_R143 | P017_CITED159 | True | FABULA: intelligence report generation using retrieval-augmented narrative construction |
| relation:P017_R155 | P017 | P017_R155 | P017_CITED175 | True | History semantic graph enhanced conversational KBQA with temporal information modeling |
| relation:P017_R165 | P017 | P017_R165 | P017_CITED189 | False | Graph attention networks, 2018 |
| relation:P017_R185 | P017 | P017_R185 | P017_CITED212 | True | Kg-rank: Enhancing large language models for medical qa with knowledge graphs and ranking techniques |
| relation:P017_R199 | P017 | P017_R199 | P017_CITED228 | True | Graphtranslator: Aligning graph model to large language model for open-ended tasks |
| relation:P017_R207 | P017 | P017_R207 | P017_CITED236 | True | A survey of large language models |
| relation:P018_R012 | P018 | P018_R012 | P018_CITED001 | True | GPT-4 technical report |
| relation:P018_R014 | P018 | P018_R014 | P018_CITED003 | True | The falcon series of open language models |
| relation:P018_R019 | P018 | P018_R019 | P018_CITED009 | True | Scaling instruction-finetuned language models |
| relation:P018_R024 | P018 | P018_R024 | P018_CITED015 | True | Mistral 7b |
| relation:P018_R044 | P018 | P018_R044 | P018_CITED035 | True | QALD-10–the 10th challenge on question answering over linked data |

## 附录 B. 154条FIX human_note原文

### B.1 review_item:P002_REV001（self_named_entities）

```
对象=review_item:P002_REV001（paper_id=P002）；告警=self_named_entities：16 个 Method 的 canonical_name 直接取自抽取产物 name，未与参考图谱对齐，14 个含中文描述；PDF p.1–4（§1 Introduction、§2 Methods、§2.1 Models、§2.2 Retriever: DPR、§2.3 Generator: BART、§2.4 Training、§2.5 Decoding）、p.7 §4.5、p.17 Appendix C、p.18 Appendix D 均已复核。保留组（10）：P002_M002“RAG-Sequence”与 P002_M003“RAG-Token”为 §2.1 原文模型名（p.3“The RAG-Sequence model...”“In the RAG-Token model...”），准确无歧义；P002_M004“隐变量文档 + 负边缘对数似然训练目标”对应 §2.4（p.4“treat the retrieved document as a latent variable”“minimize the negative marginal log-likelihood of each target”），单一训练目标，表述准确；P002_M005“固定文档编码器与索引的联合训练(只训查询编码器 + 生成器)”对应 §2.4（p.4“keep the document encoder (and index) fixed, only fine-tuning the query encoder BERTq and the BART generator”），角色清楚；P002_M008“DPR 双编码器检索器”对应 §2.2（p.3“The retrieval component pη(z|x) is based on DPR [26]. DPR follows a bi-encoder architecture”），专名+功能准确；P002_M009“BART-large 生成器”对应 §2.3（p.3“We use BART-large [32], a pre-trained seq2seq transformer”）；P002_M010“FAISS + HNSW 近似最近邻索引”对应 §3（p.4“build a single MIPS index using FAISS [23] with a Hierarchical Navigable Small World approximation”）；P002_M011“BM25 检索基线”对应 §4.5（p.7“compare RAG’s dense retriever to a word overlap-based BM25 retriever [53]... fixed BM25 system”）；P002_M014“SQuAD-tuned Q-BLEU-1 指标”对应 §3.3（p.5“evaluate using the SQuAD-tuned Q-BLEU-1 metric [42]”）；P002_M016“HuggingFace Transformers 代码移植”对应 Appendix C（p.17“After submission, We have ported our code to HuggingFace Transformers [66]... cleaner and easier to use implementation”）；这些保留项均无作者年份混入、公式号或歧义，中文功能性限定不造成含混。修正组（6）：P002_M001 | “RAG:检索增强生成的通用微调范式” → “Retrieval-Augmented Generation (RAG)” | PDF p.2 §2 Methods 原文“a general-purpose fine-tuning approach which we refer to as retrieval-augmented generation (RAG)”，去除冒号后的中文释义，保留现有别名 RAG；P002_M006 | “RAG-Sequence 的 Thorough Decoding / Fast Decoding” → “Thorough Decoding / Fast Decoding” | PDF p.4 §2.5 原文“We refer to this decoding procedure as ‘Thorough Decoding.’”“we refer to this decoding procedure as ‘Fast Decoding.’”，去掉模型前缀冗余（别名已含 RAG-Sequence、两种 Decoding）；P002_M007 | “把分类任务改写为长度 1 的目标序列” → “Length-1 Target Sequence Classification” | PDF p.3 §2.1 原文“RAG can be used for sequence classification tasks by considering the target class as a target sequence of length one”，把流程句改为术语式名称；P002_M012 | “Fairseq 训练框架与混合精度训练” → “Mixed-Precision Training” | PDF p.17 Appendix C 原文“We train all RAG models and BART baselines using Fairseq [45]. We train with mixed precision floating point arithmetic [40]”，名称混入训练框架与训练技术两概念，取其中可作方法名的训练策略并保留 Fairseq 别名；P002_M013 | “既有数据集划分与评测惯例” → “Prior-Work Dataset Splits and EM Protocol” | PDF p.4 §3.1 原文“We use the same train/dev/test splits as prior work [31, 26] and report Exact Match (EM) scores.”，把笼统“惯例”写明为既有划分与 EM 评测协议；P002_M015 | “CuratedTrec 正则答案的预处理流程” → “CuratedTrec Preprocessing” | PDF p.18 Appendix D 小节标题“CuratedTrec preprocessing”，原文说明检索 top 1000 文档并以最常匹配正则的答案作监督目标，去除“正则答案的...流程”过程性赘述。处置=CONFIRMED + FIX：整体按上述 10 项保留、6 项改名修正 canonical_name；本条目为多实体汇总，不拆分工作表记录；M006 仍聚合两种解码过程、M012 保留 Fairseq 别名的跨对象表达限制已在备注说明，供后续结构化应用评估。
```

### B.2 review_item:P002_REV005（category_missing）

```
对象=P002_M001（review_item:P002_REV005）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.2，§2 Methods，原文“We endow pre-trained, parametric-memory generation models with a non-parametric memory through a general-purpose fine-tuning approach which we refer to as retrieval-augmented generation (RAG).”并述“We build RAG models where the parametric memory is a pre-trained seq2seq transformer, and the non-parametric memory is a dense vector index of Wikipedia, accessed with a pre-trained neural retriever.”功能=组合参数化生成器与非参数化检索索引的完整 RAG 系统框架；处置=method_category由Other改为System_Architecture；理由=PDF明确定义的是检索器+生成器端到端组合的总体架构，而非单一损失、数据预处理或独立语言模型。
```

### B.3 review_item:P002_REV006（category_missing）

```
对象=P002_M002（review_item:P002_REV006）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.3，§2.1 Models，原文“RAG-Sequence Model The RAG-Sequence model uses the same retrieved document to generate the complete sequence.”并说明对 top-K 文档按 z∈top-k 边缘化；功能=整个输出序列条件于同一检索文档的 RAG 模型变体/概率分解架构；处置=method_category由Other改为System_Architecture；理由=该实体是 RAG 整体模型的序列级架构变体，不是单独的语言模型或检索模型参数本身。
```

### B.4 review_item:P002_REV007（category_missing）

```
对象=P002_M003（review_item:P002_REV007）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.3，§2.1 Models，原文“RAG-Token Model In the RAG-Token model we can draw a different latent document for each target token and marginalize accordingly.”并给出逐 token 边缘化公式；功能=每个目标 token 可使用不同隐文档并分别边缘化的 RAG 模型变体/概率分解架构；处置=method_category由Other改为System_Architecture；理由=与 RAG-Sequence 同属总体 RAG 模型结构变体，归入系统架构最贴合现有权威枚举。
```

### B.5 review_item:P002_REV008（category_missing）

```
对象=P002_M004（review_item:P002_REV008）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.4，§2.4 Training，原文“To train the retriever and generator end-to-end, we treat the retrieved document as a latent variable.”“minimize the negative marginal log-likelihood of each target, ... using stochastic gradient descent with Adam [28].”；功能=把检索文档视为隐变量并对目标序列最小化负边缘对数似然的训练目标；处置=method_category由Other改为Loss_Function；理由=PDF明确给出负边缘对数似然作为优化目标，属于损失函数类。
```

### B.6 review_item:P002_REV009（category_missing）

```
对象=P002_M005（review_item:P002_REV009）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.4，§2.4 Training，原文“We do not find this step necessary for strong performance, and keep the document encoder (and index) fixed, only fine-tuning the query encoder BERTq and the BART generator.”；功能=固定文档编码器与索引、只联合微调查询编码器和生成器的训练策略；处置=method_category由Other改为Training_Strategy；理由=PDF描述的是训练时冻结/更新哪些组件的策略选择，不是损失公式或检索模型本身。
```

### B.7 review_item:P002_REV012（category_missing）

```
对象=P002_M008（review_item:P002_REV012）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.3，§2.2 Retriever: DPR，原文“The retrieval component pη(z|x) is based on DPR [26]. DPR follows a bi-encoder architecture: pη(z|x) ∝ exp d(z) q(x)...”；并述“We use a pre-trained bi-encoder from DPR to initialize our retriever and to build the document index.”；功能=以双编码器稠密向量内积进行 top-k 文档检索的检索模型；处置=method_category由Other改为Retrieval_Model；理由=PDF明确指出检索组件采用 DPR bi-encoder 架构并给出检索概率模型，属于检索模型类。
```

### B.8 review_item:P002_REV013（category_missing）

```
对象=P002_M009（review_item:P002_REV013）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.3，§2.3 Generator: BART，原文“We use BART-large [32], a pre-trained seq2seq transformer [58] with 400M parameters.”并说明 BART 作为 parametric memory 生成器 pθ；功能=作为 RAG 生成器的预训练 seq2seq 语言模型；处置=method_category由Other改为Language_Model；理由=PDF明确其为 400M 参数的预训练 seq2seq transformer，属于语言模型类而非检索模型或架构变体本身。
```

### B.9 review_item:P002_REV014（category_missing）

```
对象=P002_M010（review_item:P002_REV014）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.4，§3 Experiments，原文“We use the document encoder to compute an embedding for each document, and build a single MIPS index using FAISS [23] with a Hierarchical Navigable Small World approximation for fast retrieval [37].”；p.17 Appendix C 还说明用 FAISS 压缩索引。功能=用 FAISS 与 HNSW 构建/压缩近似最近邻向量索引以加速 MIPS；处置=method_category由Other改为Index_Tool；理由=PDF明确其为向量检索索引构建工具与近似索引结构，归入索引工具类。
```

### B.10 review_item:P002_REV015（category_missing）

```
对象=P002_M011（review_item:P002_REV015）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.7，§4.5 Additional Results，原文“We compare RAG’s dense retriever to a word overlap-based BM25 retriever [53]. Here, we replace RAG’s retriever with a fixed BM25 system, and use BM25 retrieval scores as logits when calculating p(z|x).”；功能=基于词项重叠的 BM25 检索/排序算法，作为稠密检索器的对照检索器；处置=method_category由Other改为Retrieval_Algorithm；理由=PDF描述其按词项重叠打分并提供检索分数/logits，属于检索算法而非预训练语言模型或架构。
```

### B.11 review_item:P002_REV016（category_missing）

```
对象=P002_M012（review_item:P002_REV016）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.17，Appendix C Training setup Details，原文“We train all RAG models and BART baselines using Fairseq [45]. We train with mixed precision floating point arithmetic [40], distributing training across 8, 32GB NVIDIA V100 GPUs...”；功能=以 Fairseq 框架实施混合精度浮点训练的训练策略/配置（Fairseq 为训练工具，混合精度为训练技术）；处置=method_category由Other改为Training_Strategy；理由=按实体整体可作方法命名的部分是混合精度训练策略，归入训练策略；注=Fairseq 属软件实现，名称与实体边界问题已在 P002_REV001 修正建议中记录，不把软件框架本身误称为模型。
```

### B.12 review_item:P002_REV019（category_missing）

```
对象=P002_M015（review_item:P002_REV019）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.18，Appendix D Further Details on Open-Domain QA，小标题“CuratedTrec preprocessing”，原文“we use a pre-processing step where we first retrieve the top 1000 documents for each query, and use the answer that most frequently matches the regex pattern as the supervision target.”；功能=将 CuratedTrec 正则形式答案转换为可训练监督目标的训练数据预处理流程；处置=method_category由Other改为Data_Preprocessing；理由=PDF明确其位于训练数据准备阶段，通过检索与正则匹配选择监督答案，属于数据预处理类。
```

### B.13 review_item:P003_REV001（self_named_entities）

```
对象=review_item:P003_REV001（paper_id=P003；Zotero PDF《Edge 等 - 2025 - From Local to Global A Graph RAG Approach to Query-Focused Summarization.pdf》）；告警=self_named_entities：21 个 Method 的 canonical_name 直接取自抽取产物 name，未与参考图谱对齐，17 个含中文描述；PDF p.2–9、p.18（§1 Introduction、§2.1–§2.4、§3.1.1–§3.1.6、§3.2、§3.3、§4.1–§4.2、Appendix A.2）已复核。保留组（2）：P003_M011“GPT-4 / gpt-4-turbo(OpenAI)”见 p.9 §4.1.3“using a public OpenAI endpoint for gpt-4-turbo (2M TPM, 10k RPM)”及 p.2/p.7 使用 GPT-4，模型名与提供方清楚且别名已保留；P003_M014“向量 RAG / semantic search 基线(SS)”见 p.8 §4.1.2 Conditions“a vector RAG ‘semantic search’ approach (SS)”及 p.2 对 vector RAG 的定义，名称清楚表达基线角色与缩写 SS，保留。修正组（19）：P003_M001 | “阶段 1:源文档 → 文本块(600-token chunk,100-token 重叠)” → “Source Documents → Text Chunks” | PDF p.4 §3.1.1 标题“Source Documents → Text Chunks”，p.8 §4.1.1 记录“1669 × 600-token text chunks, with 100-token overlaps”，去除阶段号与参数赘述；P003_M002 | “阶段 2:文本块 → 实体与关系(LLM 抽取,多段式提示)” → “Text Chunks → Entities & Relationships” | PDF p.4 §3.1.2 标题同名，p.4 原文“the LLM is prompted to extract instances of important entities and the relationships between the entities from a given chunk”；P003_M003 | “阶段 2b:claim(事实性陈述)抽取” → “Claim Extraction” | PDF p.5 §3.1.2 原文“The LLM can also be prompted to extract claims about detected entities. Claims are important factual statements about entities...”；P003_M004 | “阶段 3:实体与关系 → 知识图谱(实例聚合 + 边权)” → “Entities & Relationships → Knowledge Graph” | PDF p.5 §3.1.3 标题同名，p.5 原文“these instances of entities and relationships become individual nodes and edges... duplicates for a given relationship becomes edge weights”；P003_M005 | “阶段 4:知识图谱 → 层次社区(Leiden 递归划分)” → “Knowledge Graph → Graph Communities” | PDF p.5 §3.1.4 标题同名，p.5 原文“we use Leiden community detection (Traag et al., 2019) in a hierarchical manner, recursively detecting sub-communities”；P003_M006 | “阶段 5:社区 → 社区摘要(按重要性填充 + 自底向上替换)” → “Graph Communities → Community Summaries” | PDF p.6 §3.1.5 标题同名，p.6 描述叶级按优先级加入摘要、上层“rank sub-communities... iteratively substitute sub-community summaries”；P003_M007 | “阶段 6:社区摘要 → 社区答案 → 全局答案(带 helpfulness 过滤与排序的 map-reduce)” → “Community Summaries → Community Answers → Global Answer” | PDF p.6 §3.1.6 标题同名，p.6 描述“Map community answers”“Reduce to global answer”；P003_M008 | “全局 sensemaking 问题生成(persona → task → question,K=N=M=5)” → “Global Sensemaking Question Generation” | PDF p.6 §3.2 标题“Global Sensemaking Question Generation”，p.7 Algorithm 1 与“K = M = N = 5 for a total of 125 test questions”，参数留在正文不放进名称；P003_M009 | “全局 sensemaking 评测准则(3 个目标准则 + directness 控制准则)” → “Criteria for Evaluating Global Sensemaking” | PDF p.7 §3.3 标题“Criteria for Evaluating Global Sensemaking”，p.7–8 列出 Comprehensiveness/Diversity/Empowerment 与 Directness；P003_M010 | “self-reflection 实体补抽(Gleaning)” → “Self-Reflection (Gleaning)” | PDF p.18 Appendix A.2 Self-Reflection“provide the extracted entities back to the LLM, prompting it to ‘glean’ any entities that it may have missed”；P003_M012 | “Leiden 社区检测算法(Traag et al., 2019)” → “Leiden Community Detection Algorithm” | PDF p.5 §3.1.4“Leiden community detection (Traag et al., 2019)”，作者年份应留证据不入 canonical_name；P003_M013 | “graspologic 库(Chung et al., 2019)” → “graspologic” | PDF p.9 §4.1.3“We implemented Leiden community detection using the graspologic library (Chung et al., 2019)”，去除作者年份与“库”说明，别名保留 graspologic；P003_M015 | “LLM-as-a-judge(Zheng et al., 2024)” → “LLM-as-a-Judge” | PDF p.2 §1 Introduction“the LLM-as-a-judge technique (Zheng et al., 2024)”，p.4 §2.4 再次出现，去除作者年份；P003_M016 | “Claimify(Metropolitansky and Larson, 2025)” → “Claimify” | PDF p.9 §4.2 Experiment 2“we used Claimify (Metropolitansky and Larson, 2025), an LLM-based method...”，去除作者年份；P003_M017 | “Scikit-learn 层次聚类(complete linkage,1 − ROUGE-L 距离)” → “Scikit-learn Hierarchical Clustering” | PDF p.9 §4.2“Scikit-learn’s implementation of agglomerative clustering (Pedregosa et al., 2011)... complete linkage... 1 - ROUGE-L”，配置细节留在证据，别名保留 complete linkage/ROUGE-L；P003_M018 | “LLM persona 生成(Kosinski, 2024; Salminen et al., 2024; Shin et al., 2024)” → “LLM Persona Generation” | PDF p.3 §2.3“LLM-based persona generation... (Kosinski, 2024; Salminen et al., 2024; Shin et al., 2024)”，去除多作者年份；P003_M019 | “HotPotQA(Yang et al., 2018)” → “HotPotQA” | PDF p.3 §2.3“including HotPotQA (Yang et al., 2018)”及 p.18 Appendix A.2/Figure 3，去除作者年份；P003_M020 | “in-context learning few-shot 示例(Brown et al., 2020)” → “In-Context Learning Few-Shot Examples” | PDF p.5 §3.1.2“few-shot exemplars for in-context learning (Brown et al., 2020)”，去除作者年份；P003_M021 | “层次化摘要索引(Kim et al., 2023; Sarthi et al., 2024 等)” → “Hierarchical Summarization Indexing” | PDF p.3 §2.1“other approaches that use hierarchical indexing to create summaries (similar to Kim et al. 2023; Sarthi et al. 2024)”，去除多作者年份与“等”。处置=CONFIRMED + FIX：按上述 2 项保留、19 项改名修正 canonical_name，完整覆盖 21 个实体；不拆分工作表记录。
```

### B.14 review_item:P003_REV020（category_missing）

```
对象=P003_M001（review_item:P003_REV020）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.4，§3.1.1 Source Documents → Text Chunks，原文“the documents in the corpus are split into text chunks. The LLM extracts information from each chunk for downstream processing.”；p.8 §4.1.1 记录“1669 × 600-token text chunks, with 100-token overlaps between chunks”。功能=把源文档切分为 600-token/100-token 重叠文本块的 chunking 预处理；处置=method_category由Other改为Data_Preprocessing；理由=PDF明确其为进入 LLM 抽取前的文档切分预处理步骤，属数据预处理类。
```

### B.15 review_item:P003_REV021（category_missing）

```
对象=P003_M002（review_item:P003_REV021）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.4，§3.1.2 Text Chunks → Entities & Relationships，原文“In this step, the LLM is prompted to extract instances of important entities and the relationships between the entities from a given chunk. Additionally, the LLM generates short descriptions for the entities and relationships.”；功能=通过 LLM 提示从文本块抽取实体/关系/claims 并把自然语言转为结构化图元素；处置=method_category由Other改为Data_Preprocessing；理由=PDF明确其发生在索引前处理阶段，把原始文本块抽取为知识图谱节点/边来源，属数据预处理类。
```

### B.16 review_item:P003_REV022（category_missing）

```
对象=P003_M003（review_item:P003_REV022）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.5，§3.1.2 Text Chunks → Entities & Relationships，原文“The LLM can also be prompted to extract claims about detected entities. Claims are important factual statements about entities, such as dates, events, and interactions with other entities.”；功能=从文本块中抽取关于已识别实体的 claim（事实性陈述）作为图协变量描述；处置=method_category由Other改为Data_Preprocessing；理由=PDF明确其为文本抽取/结构化预处理步骤（随后用于社区摘要），归入数据预处理。
```

### B.17 review_item:P003_REV023（category_missing）

```
对象=P003_M004（review_item:P003_REV023）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.5，§3.1.3 Entities & Relationships → Knowledge Graph，原文“these instances of entities and relationships become individual nodes and edges in the graph. Entity descriptions are aggregated and summarized for each node and edge. Relationships are aggregated into graph edges, where the number of duplicates for a given relationship becomes edge weights.”；功能=聚合抽取实例为 KG 节点/边并按重复次数赋边权的知识图谱构建/数据整合步骤；处置=method_category由Other改为Data_Preprocessing；理由=PDF明确其把抽取实例聚合、汇总、转为图数据结构（离线索引构建），属于数据处理/预处理。
```

### B.18 review_item:P003_REV026（category_missing）

```
对象=P003_M007（review_item=P003_REV026）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.6，§3.1.6 Community Summaries → Community Answers → Global Answer，原文“Map community answers. Intermediate answers are generated in parallel. The LLM is also asked to generate a score between 0-100 indicating how helpful... Answers with score 0 are filtered out.”“Reduce to global answer. Intermediate community answers are sorted in descending order of helpfulness score and iteratively added into a new context window... generate the global answer”；功能=查询时对社区摘要做 map-reduce 生成社区答案并按 helpfulness 过滤/排序合成全局答案的多阶段回答架构；处置=method_category由Other改为System_Architecture；理由=PDF明确其为 GraphRAG 查询端完整的 map-reduce 答案合成流程/系统结构，归入系统架构类。
```

### B.19 review_item:P003_REV029（category_missing）

```
对象=P003_M010（review_item:P003_REV029）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.18，Appendix A.2 Self-Reflection，原文“After entities are extracted from a chunk, we provide the extracted entities back to the LLM, prompting it to ‘glean’ any entities that it may have missed. We repeat this... until no more entities are identified.”；功能=抽取后把已抽实体回喂 LLM 做 self-reflection 补抽遗漏实体的 KG 抽取预处理迭代；处置=method_category由Other改为Data_Preprocessing；理由=PDF明确其服务于离线实体抽取补全，属文本/知识抽取预处理步骤（与 §3.1.2 抽取同阶段）；归入数据预处理。
```

### B.20 review_item:P003_REV030（category_missing）

```
对象=P003_M011（review_item:P003_REV030）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.9，§4.1.3 Configuration，原文“using a public OpenAI endpoint for gpt-4-turbo (2M TPM, 10k RPM)”；p.2/p.7 亦述使用 GPT-4；功能=GraphRAG 用于实体/关系抽取、社区摘要与回答生成的预训练 GPT-4/gpt-4-turbo 大语言模型；处置=method_category由Other改为Language_Model；理由=PDF明确其为所使用的 LLM（GPT-4 系列），属于语言模型类。
```

### B.21 review_item:P003_REV033（category_missing）

```
对象=P003_M014（review_item:P003_REV033）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.8，§4.1.2 Conditions，原文“a vector RAG ‘semantic search’ approach (SS): An implementation of vector RAG in which text chunks are retrieved and added to the available context window until the specified token limit is reached.”；功能=仅按向量语义相似度检索 chunk 并拼入上下文窗口的 vector RAG 基线系统；处置=method_category由Other改为System_Architecture；理由=PDF明确其为完整基线系统/流程实现（SS 条件），归入系统架构类。
```

### B.22 review_item:P004_REV001（self_named_entities）

```
对象=review_item:P004_REV001（paper_id=P004；Zotero PDF《Gutiérrez 等 - 2025 - HippoRAG Neurobiologically Inspired Long-Term Memory for Large Language Models.pdf》）；告警=self_named_entities：24 个 Method 的 canonical_name 直接取自抽取产物 name，未与参考图谱对齐，17 个含中文描述；PDF 物理 p.1–7、p.23、p.29（§1、§2.1–2.3、§3.2、§3.4、§5.1、Appendix C、Appendix H）已复核。保留组（5）：P004_M011“GPT-3.5-turbo-1106”见 p.6 §3.4 原文“By default, we use GPT-3.5-turbo-1106 [55] with temperature of 0 as our LLM L”，模型ID精确无歧义；P004_M012“Contriever”见 p.6 同句“Contriever [35] or ColBERTv2 [70] as our retriever M”及 p.5 §3.2 基线列表，专名准确；P004_M013“ColBERTv2”见 p.6 同句与 p.5 §3.2，专名准确；P004_M016“RAPTOR”见 p.5 §3.2“we compare against two recent LLM-augmented baselines... RAPTOR [71], which constructs summary nodes to ease retrieval from long documents”，专名准确；P004_M017“IRCoT”见 p.5 §3.2“we also include the multi-step retrieval method IRCoT [78] as a baseline”，专名准确。修正组（19）：P004_M001 | “HippoRAG 总体框架(离线索引 + 在线检索)” → “HippoRAG” | PDF p.1 标题“HippoRAG: Neurobiologically Inspired Long-Term Memory for Large Language Models”，p.3 §2.2“Our proposed approach, HippoRAG...”，去除中文结构与“总体框架”赘述；P004_M002 | “基于 OpenIE 的无 schema KG 构建(phrase nodes + relation edges)” → “OpenIE-based Schemaless KG Construction” | PDF p.3 §2.2“extract knowledge graph (KG) triples. The KG is schemaless and this process is known as open information extraction (OpenIE)”，p.4 §2.3 提取 noun phrase nodes N 与 relation edges E；P004_M003 | “两步提示的抽取流程(先段落 NER,再带实体列表做 OpenIE)” → “Two-Step OpenIE Prompting” | PDF p.4 §2.3“we first extract a set of named entities from each passage. We then add the named entities to the OpenIE prompt... this two-step prompt configuration leads to an appropriate balance”，合并为术语名并保留两步提示含义；P004_M004 | “同义短语边(synonymy edges E')” → “Synonymy Edges (E')” | PDF p.4 §2.3“we use M to add the extra set of synonymy relations E′... when the cosine similarity between two entity representations in N is above a threshold τ”，p.5 Table 1 列“Contriever Synonym Edges (E′)”；P004_M005 | “查询 NER 与 query nodes 链接(R_q)” → “Query NER and Query Node Linking” | PDF p.3 §2.2“our LLM-based neocortex extracts a set of salient named entities from a query... linked to nodes in our KG... we refer to these selected nodes as query nodes”，p.4 §2.3 定义 Rq；P004_M006 | “在 KG 上运行个性化 PageRank(PPR)做单步图搜索” → “PPR-based Single-Step Graph Search” | PDF p.2 原文“runs the Personalized PageRank (PPR) algorithm [30] on the KG... essentially performing multi-hop reasoning in a single retrieval step”，p.4 §2.2 同述；P004_M007 | “节点概率经矩阵 P 聚合为段落得分” → “Node-to-Passage Score Aggregation” | PDF p.4 §2.2“we aggregate the output PPR node probability over the previously indexed passages and use that to rank them for retrieval”，p.4 §2.3 定义 |N|×|P| 矩阵 P；P004_M008 | “Node specificity(节点特异性,局部化的 IDF 替代信号)” → “Node Specificity” | PDF p.5 §2.3 小标题“Node Specificity”及“we propose node specificity as an alternative IDF signal which requires only local signals”，去除中文释义；P004_M009 | “Uncertainty Ensemble(不确定性集成,附录 F.2)” → “Uncertainty Ensemble” | PDF p.26–27 Appendix F.2“we introduce an ensembling setting where HippoRAG scores are ensembled with dense retrievers...”，表 13/14 行名“Uncertainty Ensemble”；P004_M010 | “Hippocampal memory indexing theory(Teyler & Discenna, 1986)” → “Hippocampal Memory Indexing Theory” | PDF p.3 §2.1 小标题“The Hippocampal Memory Indexing Theory”及“Teyler and Discenna [75] propose...”，作者年份留证据不入 canonical_name；P004_M014 | “BM25 / GTR 基线” → “BM25 / GTR” | PDF p.5 §3.2“We compare against several strong and widely used retrieval methods: BM25 [69], Contriever [35], GTR [53] and ColBERTv2 [70]”，p.6 Table 2 列 BM25/GTR 行，去除“基线”说明；P004_M015 | “Propositionizer(Dense X Retrieval)” → “Propositionizer” | PDF p.5 §3.2“Propositionizer [10], which rewrites passages into propositions”，论文标题括注不入 canonical_name；P004_M018 | “REBEL / Llama-3.1-Instruct(OpenIE 对照)” → “REBEL / Llama-3.1-Instruct” | PDF p.7 §5.1“we replace it with an end-to-end OpenIE model REBEL [34] as well as the 8B and 70B instruction-tuned versions of Llama-3.1”，p.23 Appendix C“We use GPT-3.5 Turbo, REBEL [34] and Llama-3.1 (8B and 70B) [1] for OpenIE ablation experiments”，去除“OpenIE 对照”备注；P004_M019 | “Personalized PageRank 算法(Haveliwala, 2002)” → “Personalized PageRank” | PDF p.3 §2.2“we leverage the Personalized PageRank (PPR) algorithm [30]”，p.13 参考文献[30]“T. H. Haveliwala. Topic-sensitive pagerank...”，去除中文“算法”与作者年份；P004_M020 | “python-igraph(PPR 实现)” → “python-igraph” | PDF p.29 Appendix H“We use the python-igraph [13] implementation of the PPR algorithm”，去除功能括注；P004_M021 | “Elasticsearch(BM25 实现)” → “Elasticsearch” | PDF p.29 Appendix H“For BM25, we employ Elastic Search [24]”，p.12 参考文献[24]为 Elasticsearch 专著，统一为产品名 Elasticsearch；P004_M022 | “OpenIE 范式与 1-shot 提示” → “OpenIE with 1-Shot Prompting” | PDF p.4 §2.3“This process is done via 1-shot prompting of the LLM with the prompts shown in Appendix I”，p.3 §2.2 指明该过程为 OpenIE；P004_M023 | “CaRB 评测框架” → “CaRB” | PDF p.7 §5.1“We then perform a small-scale intrinsic evaluation using the CaRB [6] framework for OpenIE”，去除“评测框架”说明；P004_M024 | “IRCoT 的多步检索实现与 QA reader 提示” → “IRCoT Multi-Step Retrieval and QA Reader Prompting” | PDF p.29 Appendix H“For multi-step retrieval, we use the same prompt implementation as IRCoT [78] and retrieve the top-10 passages at each step... For the QA reader, we use top-5 retrieved passages as the context and 1-shot QA demonstration with CoT prompting strategy [78]”，去除中文过程性描述。处置=CONFIRMED + FIX：按上述 5 项保留、19 项改名修正 canonical_name，完整覆盖 24 个实体；不拆分工作表记录；BM25/GTR、REBEL/Llama 等跨对象合并命名限制已在备注说明。
```

### B.23 review_item:P004_REV003（category_missing）

```
对象=P004_M001（review_item:P004_REV003）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF 物理 p.1、p.3 §2.2 Overview 原文“Our proposed approach, HippoRAG, is closely inspired by the process described above... each component of our method corresponds to one of the three components of human long-term memory”，并分 Offline Indexing 与 Online Retrieval 两阶段描述整体流程；功能=检索器+LLM+KG+PPR 组成的端到端检索框架；处置=method_category由Other改为System_Architecture；理由=对象是整篇提出的 HippoRAG 总体架构，不是单一模型、算法或预处理步骤。
```

### B.24 review_item:P004_REV004（category_missing）

```
对象=P004_M002（review_item:P004_REV004）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF 物理 p.3 §2.2“extract knowledge graph (KG) triples. The KG is schemaless and this process is known as open information extraction (OpenIE)”，p.4 §2.3“we first use L to extract a set of noun phrase nodes N and relation edges E from each passage in P via OpenIE”；功能=从语料段落抽取无 schema 知识图谱三元组作为离线索引构建；处置=method_category由Other改为Data_Preprocessing；理由=属于把原始文本转换为结构化索引输入的预处理/知识抽取步骤。
```

### B.25 review_item:P004_REV005（category_missing）

```
对象=P004_M003（review_item:P004_REV005）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF 物理 p.4 §2.3 原文“Specifically, we first extract a set of named entities from each passage. We then add the named entities to the OpenIE prompt to extract the final triples... this two-step prompt configuration leads to an appropriate balance between generality and bias towards named entities”，p.29 Figure 7/9 给出提示；功能=先段落 NER 再带实体列表做 OpenIE 的两步抽取流程；处置=method_category由Other改为Data_Preprocessing；理由=该对象是离线抽取知识三元组的提示流程，属于数据处理阶段。
```

### B.26 review_item:P004_REV006（category_missing）

```
对象=P004_M004（review_item:P004_REV006）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF 物理 p.4 §2.3“we use M to add the extra set of synonymy relations E′ discussed above when the cosine similarity between two entity representations in N is above a threshold τ”，p.3 §2.2 说明其作用是在 KG 中为相似短语补充边；功能=按检索编码器余弦相似度阈值在短语节点间补充同义边；处置=method_category由Other改为Data_Preprocessing；理由=属于构建/扩充索引图谱的预处理操作，不是检索模型或融合方法。
```

### B.27 review_item:P004_REV007（category_missing）

```
对象=P004_M005（review_item:P004_REV007）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF 物理 p.3 §2.2“our LLM-based neocortex extracts a set of salient named entities from a query... These named entities are then linked to nodes in our KG based on the similarity determined by retrieval encoders; we refer to these selected nodes as query nodes”，p.4 §2.3 定义 Rq 为与查询命名实体余弦相似度最高的 KG 节点；功能=在线检索时抽取查询命名实体并链接为 PPR 种子节点；处置=method_category由Other改为Retrieval_Algorithm；理由=属于检索阶段确定查询种子节点的算法步骤，不独立构成检索模型。
```

### B.28 review_item:P004_REV008（category_missing）

```
对象=P004_M006（review_item:P004_REV008）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF 物理 p.2“runs the Personalized PageRank (PPR) algorithm [30] on the KG, using the query concepts as the seeds... essentially performing multi-hop reasoning in a single retrieval step”，p.4 §2.2“we run the PPR algorithm over the hippocampal index”；功能=以查询节点为种子在 KG 上运行 PPR 做单步多跳图检索；处置=method_category由Other改为Retrieval_Algorithm；理由=该实体是 HippoRAG 的在线图检索算法步骤（PPR 本身另见 P004_M019）。
```

### B.29 review_item:P004_REV009（category_missing）

```
对象=P004_M007（review_item:P004_REV009）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF 物理 p.4 §2.2“we aggregate the output PPR node probability over the previously indexed passages and use that to rank them for retrieval”，p.4 §2.3“This indexing process defines a |N| × |P| matrix P, which contains the number of times each noun phrase in the KG appears in each original passage”，p.5 描述以段落得分排序检索；功能=用节点-段落矩阵 P 将 PPR 节点概率聚合为段落检索分数；处置=method_category由Other改为Retrieval_Algorithm；理由=属于检索排序的打分聚合步骤。
```

### B.30 review_item:P004_REV010（category_missing）

```
对象=P004_M008（review_item:P004_REV010）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF 物理 p.5 §2.3 Node Specificity 原文“we propose node specificity as an alternative IDF signal which requires only local signals... We define the node specificity of node i as si = |Pi|−1... Node specificity is used in retrieval by multiplying each query node probability... before PPR”；功能=以局部化的节点特异性信号在 PPR 前调制查询节点概率；处置=method_category由Other改为Retrieval_Algorithm；理由=属于检索阶段的节点加权算法信号，与全局 IDF 对应。
```

### B.31 review_item:P004_REV011（category_missing）

```
对象=P004_M009（review_item:P004_REV011）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF 物理 p.26–27 Appendix F.2 原文“we introduce an ensembling setting where HippoRAG scores are ensembled with dense retrievers when our parahippocampal region shows uncertainty... The final passage score for uncertainty ensembling is the average of the HippoRAG scores and standard passage retrieval using model M, both of which are first normalized into the 0 to 1 over all passages”，p.27 Table 13/14 行名“Uncertainty Ensemble”；功能=在查询-实体链接置信度低时把 HippoRAG 得分与稠密检索器得分归一化后平均融合；处置=method_category由Other改为Fusion_Method；理由=本质是两路检索分数的集成融合策略。
```

### B.32 review_item:P004_REV013（category_missing）

```
对象=P004_M011（review_item:P004_REV013）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF 物理 p.6 §3.4 原文“By default, we use GPT-3.5-turbo-1106 [55] with temperature of 0 as our LLM L and Contriever [35] or ColBERTv2 [70] as our retriever M”，p.23 Appendix C“GPT-3.5 Turbo (1106)”用于 OpenIE；功能=承担段落 NER、OpenIE 抽取与查询实体抽取的指令微调大语言模型；处置=method_category由Other改为Language_Model；理由=对象是作为 backbone 使用的预训练语言模型，符合已有 GPT/BART 归入 Language_Model 的口径。
```

### B.33 review_item:P004_REV014（category_missing）

```
对象=P004_M012（review_item:P004_REV014）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF 物理 p.6 §3.4“Contriever [35] or ColBERTv2 [70] as our retriever M”，p.5 §3.2 将其列为检索基线，p.29 Appendix H 使用 HuggingFace 的 Contriever 实现；功能=稠密检索编码器，用于查询/短语表示及同义边相似度计算；处置=method_category由Other改为Retrieval_Model；理由=对象是稠密检索模型（双编码器），不是检索流程算法或索引工具。
```

### B.34 review_item:P004_REV015（category_missing）

```
对象=P004_M013（review_item:P004_REV015）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF 物理 p.6 §3.4“Contriever [35] or ColBERTv2 [70] as our retriever M”，p.5 §3.2 列 ColBERTv2 为基线，p.29 Appendix H 使用 HuggingFace 的 ColBERTv2 实现；功能=用于检索与同义边计算的后期交互稠密检索模型；处置=method_category由Other改为Retrieval_Model；理由=对象是检索模型而非检索策略或工具。
```

### B.35 review_item:P004_REV017（category_missing）

```
对象=P004_M015（review_item:P004_REV017）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF 物理 p.5 §3.2“we compare against two recent LLM-augmented baselines: Propositionizer [10], which rewrites passages into propositions”，p.6 Table 2 列 Proposition 基线；功能=将段落改写为命题（propositions）以供检索的文本改写模型/流程；处置=method_category由Other改为Data_Preprocessing；理由=其在本文被描述为段落到命题的改写步骤，属于检索前的数据/文本预处理，不同于独立检索编码器。
```

### B.36 review_item:P004_REV018（category_missing）

```
对象=P004_M016（review_item:P004_REV018）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF 物理 p.5 §3.2“RAPTOR [71], which constructs summary nodes to ease retrieval from long documents”，p.6 Table 2 列 RAPTOR 及 RAPTOR (ColBERTv2)；功能=递归摘要建树并基于摘要节点检索的 LLM 增强 RAG 基线框架；处置=method_category由Other改为System_Architecture；理由=对象是完整的层次化索引+检索系统架构，与 GraphRAG/LightRAG 等 RAG 框架归入 System_Architecture 的口径一致。
```

### B.37 review_item:P004_REV019（category_missing）

```
对象=P004_M017（review_item:P004_REV019）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF 物理 p.5 §3.2“we also include the multi-step retrieval method IRCoT [78] as a baseline”，p.6 Table 3 列出 IRCoT + 各检索器，p.7 §4 说明其迭代多步检索与 HippoRAG 互补；功能=将思维链推理与检索交替进行的多步迭代检索方法；处置=method_category由Other改为Retrieval_Algorithm；理由=其核心是迭代检索控制算法，不是单一检索编码器或完整系统架构。
```

### B.38 review_item:P004_REV020（category_missing）

```
对象=P004_M018（review_item:P004_REV020）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF 物理 p.7 §5.1“we replace it with an end-to-end OpenIE model REBEL [34] as well as the 8B and 70B instruction-tuned versions of Llama-3.1”，p.23 Appendix C“We use GPT-3.5 Turbo, REBEL [34] and Llama-3.1 (8B and 70B) [1] for OpenIE ablation experiments”；功能=在消融中替换 GPT-3.5 的 OpenIE 抽取模型（REBEL 与 Llama-3.1-Instruct）；处置=method_category由Other改为Data_Preprocessing；理由=二者在本篇的具体用途是知识图谱三元组抽取预处理；备注 REBEL 为端到端关系抽取模型、Llama-3.1 为语言模型，实体合并存在跨类限制。
```

### B.39 review_item:P004_REV023（category_missing）

```
对象=P004_M021（review_item:P004_REV023）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF 物理 p.29 Appendix H“For BM25, we employ Elastic Search [24]”，p.12 参考文献[24]为 Elasticsearch 专著，p.6 Table 2 列 BM25 结果；功能=用于 BM25 检索建索引与查询的搜索引擎；处置=method_category由Other改为Index_Tool；理由=对象是检索/索引基础设施工具，与 FAISS 等检索索引工具归入 Index_Tool 的口径一致。
```

### B.40 review_item:P004_REV024（category_missing）

```
对象=P004_M022（review_item:P004_REV024）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF 物理 p.3 §2.2“this process is known as open information extraction (OpenIE)”，p.4 §2.3“This process is done via 1-shot prompting of the LLM with the prompts shown in Appendix I”，p.29 Appendix I Figure 7/9 给出 NER 与 OpenIE 提示；功能=用 1-shot 提示让 LLM 执行开放式信息抽取的范式；处置=method_category由Other改为Data_Preprocessing；理由=属于从文本抽取结构化三元组的预处理提示策略。
```

### B.41 review_item:P005_REV001（self_named_entities）

```
对象=review_item:P005_REV001（paper_id=P005）；告警=self_named_entities：16 个 Method 的 canonical_name 直接取自抽取产物，未与参考图谱对齐，9 个含中文描述；PDF p.1–6（§1 Introduction、§2 Methodology、§2.1–§2.3）、p.9–10 相关段落均已复核。保留组（5）：P005_M006“LLaMA3-8B”见 p.6 §3.1“use LLaMA3-8B (Dubey et al., 2024) as the LLM for KG construction and response generation”，模型名与 PDF 一致；P005_M007“mxbaiembed-large”见 p.6 §3.1“mxbaiembed-large (Li and Li, 2024) as the embedding model”，与 PDF 一致；P005_M008“bge-reranker-large(cross-encoder reranker)”见 p.6 §3.1“bge-reranker-large (Xiao et al., 2023) as the cross-encoder reranker”，括号内为准确功能限定且别名已保留，无歧义；P005_M014“LLM-only 基线”见 p.6 §3.1 Baselines“LLM-only, which directly instructs LLMs to generate responses to user queries without any additional retrieval mechanisms”，名称与基线角色清楚；P005_M015“HotpotQA 官方评测脚本”见 p.6 §3.1 Evaluation Metrics“we use the evaluation script provided by HotpotQA to measure the F1 score, precision, and recall”，名称准确描述该工具（实体类型问题另见分类裁决）。修正组（11）：P005_M001 | “KG$^{2}$RAG 三阶段框架” → “KG2RAG” | PDF p.2 §2 Methodology 原文“we propose a novel Knowledge Graph-Guided Retrieval Augmented Generation framework, called KG2RAG”，去除 LaTeX 上标语法与“三阶段框架”中文赘述；P005_M002 | “Document Offline Processing:chunk–KG 关联(式 1)” → “Chunk-KG Association” | PDF p.2 §2.1 Document Offline Processing 原文“we associate them with a KG... linkages between chunks and a specific KG G = {(h, r, t, c) | c∈D}, (1)”，去除公式号，别名保留 Document Offline Processing；P005_M003 | “Graph-guided Expansion:种子 chunk 的 m 跳图扩展(式 3–5)” → “Graph-guided Expansion” | PDF p.3–4 §2.2 原文标题词“Graph-guided Expansion”及式(3)–(5)，去除公式号与过程性中文；P005_M004 | “KG-based Context Organization — Serving as a Filter(式 6–7)” → “KG-based Context Organization — Serving as a Filter” | PDF p.4–5 §2.3 小节标题与式(6)–(7)，仅去除公式号；P005_M005 | “KG-based Context Organization — Serving as an Arranger(式 8)” → “KG-based Context Organization — Serving as an Arranger” | PDF p.5 §2.3 原文与式(8)，仅去除公式号；P005_M009 | “BFS / DFS / 最大生成树等经典图算法” → “BFS / DFS / Maximum Spanning Tree” | PDF p.4 §2.2“breadth-first search (BFS) algorithm”、p.4–5 §2.3“maximum spanning tree (MST)... Ti = MST(Bi). (7)”、p.5“depth-first search (DFS) algorithm”，去除含糊的“等经典图算法”，改名后仍为多算法集合，建议后续按算法拆分；P005_M010 | “Semantic RAG(Jiang et al., 2023)” → “Semantic RAG” | PDF p.6 §3.1 Baselines 原文“Semantic RAG (Jiang et al., 2023), which employs a semantic-based approach...”，作者年份应留在证据而非 canonical_name；P005_M011 | “Hybrid RAG(Gao et al., 2021 + BM25)” → “Hybrid RAG” | PDF p.6 §3.1 Baselines 原文“Hybrid RAG (Gao et al., 2021), which combines a semantic-based retrieval method with a keyword-based retrieval method (e.g., BM25)...”，去除作者年份与组成式“+ BM25”，别名已保留 BM25；P005_M012 | “GraphRAG(Edge et al., 2024)” → “GraphRAG” | PDF p.6 §3.1 Baselines 原文“GraphRAG (Edge et al., 2024), which constructs a graph-based index with an LLM...”，去除作者年份；P005_M013 | “LightRAG(Guo et al., 2024)” → “LightRAG” | PDF p.6 §3.1 Baselines 原文“LightRAG (Guo et al., 2024), which acts as a lightweight version of GraphRAG...”，去除作者年份；P005_M016 | “按句子/段落结构切 chunk 的既有做法” → “Sentence/Paragraph-based Chunking” | PDF p.2 §2.1 原文“all documents are first split into n chunks based on the structure of sentences and paragraphs given a predefined chunk size”，把流程描述改为简洁术语。处置=CONFIRMED + FIX：按上述 5 项保留、11 项改名修正 canonical_name，完整覆盖 16 个实体；不改工作表结构、不拆分记录。
```

### B.42 review_item:P005_REV005（category_missing）

```
对象=P005_M001（review_item:P005_REV005）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.2，§2 Methodology 及引言延续段，原文“we propose a novel Knowledge Graph-Guided Retrieval Augmented Generation framework, called KG2RAG”；并述 workflow“including document offline processing (Sec. 2.1), KG-enhanced chunk retrieval (Sec. 2.2), and KG-based context organization (Sec. 2.3)”。功能=由离线处理、KG增强检索、上下文组织三阶段组成的 KG2RAG 总体框架；处置=method_category由Other改为System_Architecture；理由=PDF明确其为完整 RAG 系统框架，不是单一组件或模型。
```

### B.43 review_item:P005_REV006（category_missing）

```
对象=P005_M002（review_item:P005_REV006）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.2，§2.1 Document Offline Processing，原文“To capture the rich fact-level relationships among these chunks, we associate them with a KG... implementing it by providing appropriate prompts ... to LLMs.”“linkages between chunks and a specific KG, which can be given as G = {(h, r, t, c) | c ∈ D}, (1)”。功能=离线把文档分块通过 LLM 提示抽取实体关系并建立 chunk–KG 关联的文档预处理/知识抽取阶段；处置=method_category由Other改为Data_Preprocessing；理由=PDF指出该阶段对原始文档做离线结构化预处理并仅需一次构建、支持增量更新，归入数据预处理。
```

### B.44 review_item:P005_REV007（category_missing）

```
对象=P005_M003（review_item:P005_REV007）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.3–4，§2.2 KG-enhanced Chunk Retrieval，原文“we first get the relevant subgraph of Dq... (3)”“we traverse the m-hop neighborhood of Gq to get the expanded subgraph Gqm... traverse(G, Gq0, m), (4)”“Dqm = {c | (h, r, t, c) ∈ Gqm} ⊆ D, (5)”。功能=在 KG 上对种子 chunk 做 m 跳邻域扩展以扩充检索 chunk 集合的图引导检索扩展算法；处置=method_category由Other改为Retrieval_Algorithm；理由=PDF明确其处于两阶段检索的扩展阶段，通过图上遍历返回新检索 chunk 集合，属于检索算法。
```

### B.45 review_item:P005_REV010（category_missing）

```
对象=P005_M006（review_item:P005_REV010）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.6，§3.1 Experiment Setup，原文“For KG2RAG and all baseline methods, we use LLaMA3-8B (Dubey et al., 2024) as the LLM for KG construction and response generation”；功能=用于 KG 构建与回答生成的预训练大语言模型；处置=method_category由Other改为Language_Model；理由=PDF明确其为生成/构建所用 LLM，属于语言模型类。
```

### B.46 review_item:P005_REV011（category_missing）

```
对象=P005_M007（review_item:P005_REV011）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.6，§3.1 Experiment Setup，原文“mxbaiembed-large (Li and Li, 2024) as the embedding model”；p.3 §2.2 说明“the similarity function s(·) employs an embedding model (Nussbaum et al., 2024; Li and Li, 2024) to transfer the query and chunks into high-dimensional representations, followed by computing their cosine similarity”。功能=把查询与 chunk 编码为稠密向量用于余弦相似度检索的嵌入模型；处置=method_category由Other改为Retrieval_Model；理由=PDF明确其在检索相似度计算中充当嵌入编码模型（非生成式语言模型），归入检索模型最贴合。
```

### B.47 review_item:P005_REV012（category_missing）

```
对象=P005_M008（review_item:P005_REV012）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.5，§2.3，原文“We calculate the relevance scores between MSTs and the user query based on their triplet representations using a cross-encoder reranking function (Xiao et al., 2023)... (8)”；p.6 §3.1 原文“bge-reranker-large (Xiao et al., 2023) as the cross-encoder reranker for both Hybrid RAG and KG2RAG”。功能=作为交叉编码器重排器对候选表示与查询相关性打分的预训练检索重排模型；处置=method_category由Other改为Retrieval_Model；理由=PDF明确其为 cross-encoder reranker 并在检索流程中计算相关性分数，属检索阶段模型（非生成式语言模型或融合策略本身）。
```

### B.48 review_item:P005_REV014（category_missing）

```
对象=P005_M010（review_item:P005_REV014）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.6，§3.1 Baselines，原文“Semantic RAG (Jiang et al., 2023), which employs a semantic-based approach to retrieve relevant chunks. These chunks are concatenated into the prompt and fed into the LLMs for response generation.”；功能=仅用语义检索召回 chunk 并拼接提示交 LLM 生成的 RAG 基线系统；处置=method_category由Other改为System_Architecture；理由=PDF描述的是完整语义检索+生成基线方案，属于系统/流程架构而非单一检索模型或语言模型。
```

### B.49 review_item:P005_REV015（category_missing）

```
对象=P005_M011（review_item:P005_REV015）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.6，§3.1 Baselines，原文“Hybrid RAG (Gao et al., 2021), which combines a semantic-based retrieval method with a keyword-based retrieval method (e.g., BM25) for chunk retrieval. The retrieved chunks are subsequently merged through a cross-encoder reranker.”；功能=融合语义检索与关键词/BM25检索两路结果并用 cross-encoder 合并的混合 RAG 基线；处置=method_category由Other改为Fusion_Method；理由=PDF明确其把两类检索方法组合/合并（combined/merged），在现有枚举中 Fusion_Method 最具体贴合。
```

### B.50 review_item:P005_REV016（category_missing）

```
对象=P005_M012（review_item:P005_REV016）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.6，§3.1 Baselines，原文“GraphRAG (Edge et al., 2024), which constructs a graph-based index with an LLM. GraphRAG derives a knowledge graph from the source documents and pre-generates community summaries for clustered entities. Given a query, it generates partial responses with each related community summary and aggregates them into the final answer.”；功能=构建图索引与社区摘要、生成局部回答再聚合的完整 GraphRAG 基线框架；处置=method_category由Other改为System_Architecture；理由=PDF描述的是检索+摘要+生成聚合的整体 RAG 架构，属于系统架构类。
```

### B.51 review_item:P005_REV017（category_missing）

```
对象=P005_M013（review_item:P005_REV017）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.6，§3.1 Baselines，原文“LightRAG (Guo et al., 2024), which acts as a lightweight version of GraphRAG. LightRAG extracts entities and relations from the source documents and generates a short description of each entity for retrieval. The retrieved information is unified with the query and fed into the LLM for generation.”；功能=抽取实体关系并生成实体描述供检索、再与查询组合送入 LLM 的轻量级 GraphRAG 基线系统；处置=method_category由Other改为System_Architecture；理由=PDF描述其完整检索生成流程与框架定位，属于系统架构类。
```

### B.52 review_item:P005_REV020（category_missing）

```
对象=P005_M016（review_item:P005_REV020）；R10触发时method_category=null，当前已自动填Other（before=null, after=Other, auto_fixed=true）；PDF p.2，§2.1 Document Offline Processing，原文“all documents are first split into n chunks based on the structure of sentences and paragraphs given a predefined chunk size, which can be given as D = {c1, . . . , cn}.”；功能=按句子/段落结构与预定义长度切分文档的 chunking 预处理；处置=method_category由Other改为Data_Preprocessing；理由=PDF明确其为进入检索前的文档切分/预处理步骤，属于数据预处理类。
```

### B.53 review_item:P006_REV001（self_named_entities）

```
对象=review_item:P006_REV001（paper_id=P006；Zotero PDF《Guu 等 - 2020 - REALM Retrieval-Augmented Language Model Pre-Training.pdf》）；告警=self_named_entities：18 个 Method 的 canonical_name 直接取自抽取产物 name，未与参考图谱对齐（本篇无人图谱），13 个含中文描述、16 个已补英文别名（共 24 条）；PDF p.1–8（§1 Introduction、§3.2 Model architecture、§3.3 Training、§3.4 Injecting inductive biases into pre-training、§4.2 Approaches compared、§4.3 Implementation Details）已复核。保留组（3）：P006_M008“BERT”见 p.3 §3.2 原文“We implement the embedding functions using BERT-style Transformers (Devlin et al., 2018).”，专名准确；P006_M009“Maximum Inner Product Search (MIPS)”见 p.2 原文“selection of the best documents can be formulated as Maximum Inner Product Search (MIPS).”及 p.4 §3.3“we can employ Maximum Inner Product Search (MIPS) algorithms to find the approximate top k documents，using running time and storage space that scale sub-linearly with the number of documents”，全称+缩写准确；P006_M010“Inverse Cloze Task (ICT)”见 p.5 §3.4 原文“we warm-start Embedinput and Embeddoc using a simple training objective known as the Inverse Cloze Task (ICT) where, given a sentence, the model is trained to retrieve the document where that sentence came from.”，全称+缩写准确。修正组（15）：P006_M001 | “REALM(Retrieval-Augmented Language Model pre-training)” → “Retrieval-Augmented Language Model Pre-Training (REALM)” | PDF p.1 §1 原文“we propose a novel framework, Retrieval-Augmented Language Model (REALM) pre-training”，p.4 Figure 2 图注“The overall framework of REALM.”，统一为“全称 (缩写)”并规范大小写与空格；P006_M002 | “神经知识检索器(neural knowledge retriever)” → “Neural Knowledge Retriever” | PDF p.3 §3.2 原文“the two key components: the neural knowledge retriever, which models p(z | x), and the knowledge-augmented encoder”，去除中文描述；P006_M003 | “知识增强编码器(knowledge-augmented encoder)” → “Knowledge-Augmented Encoder” | PDF p.3 §3.2 小标题“Knowledge-Augmented Encoder Given an input x and a retrieved document z, the knowledge-augmented encoder defines p(y | z, x).”，去除中文；P006_M004 | “异步 MIPS 索引刷新(asynchronous MIPS refreshes)” → “Asynchronous MIPS Refreshes” | PDF p.4 §3.3 小标题“Implementing asynchronous MIPS refreshes”及原文“Our solution is to ‘refresh’ the index by asynchronously re-embedding and re-indexing all documents every several hundred training steps.”，p.5 Figure 3 图注“REALM pre-training with asynchronous MIPS refreshes”，去除中文；P006_M005 | “Salient span masking(显著片段掩码)” → “Salient Span Masking” | PDF p.5 §3.4 原文“Salient span masking During REALM pre-training, we want to focus on examples x that require world knowledge to predict the masked tokens… we mask salient spans such as ‘United Kingdom’ or ‘July 1969’.”，去除中文括注；P006_M006 | “Null document(空文档)” → “Null Document” | PDF p.5 §3.4 原文“Null document Even with salient span masking, not all masked tokens require world knowledge to predict. We model this by adding an empty null document ∅ to the top k retrieved documents，allowing appropriate credit to be assigned to a consistent sink when no retrieval is necessary.”，去除中文；P006_M007 | “禁止平凡检索(prohibiting trivial retrievals)” → “Prohibiting Trivial Retrievals” | PDF p.5 §3.4 原文“Prohibiting trivial retrievals If the pre-training corpus X and the knowledge corpus Z are the same, there exists a trivial retrieval candidate z that is too informative… For this reason, we exclude this trivial candidate during pre-training.”，去除中文；P006_M011 | “BERT-base uncased 预训练权重” → “BERT-base uncased” | PDF p.5 §3.4 原文“we warm-start it with BERT pre-training—specifically, the uncased BERT-base model (12 layers, 768 hidden units, 12 attention heads).”，去除中文“预训练权重”说明；P006_M012 | “CoNLL-2003 NER 标注器” → “CoNLL-2003 NER Tagger” | PDF p.5 §3.4 原文“We use a BERT-based tagger trained on CoNLL-2003 data (Sang & De Meulder, 2003) to identify named entities, and a regular expression to identify dates.”，中文“标注器”改为英文 Tagger；P006_M013 | “Masked language modeling (MLM) 损失” → “Masked Language Modeling (MLM) Loss” | PDF p.3–4 §3.2 原文“we use the same masked language modeling (MLM) loss as in Devlin et al. (2018)”，中文“损失”改为英文 Loss；P006_M014 | “Span 抽取式答案模型(沿阅读理解工作)” → “Span Extraction Answer Model” | PDF p.4 §3.2 原文“Following previous reading comprehension work (Rajpurkar et al., 2016; Seo et al., 2016; Lee et al., 2016; Clark & Gardner, 2017), we will assume that the answer y can be found as a contiguous sequence of tokens in some document z.”及“p(y | z, x) ∝ exp MLP hSTART(s); hEND(s)”，去除过程性中文括注；P006_M015 | “ORQA(Lee et al., 2019)” → “ORQA” | PDF p.6 §4.2 原文“ORQA (Lee et al., 2019) formulates Open-QA using a similar latent variable model”，p.7 Table 1 列“ORQA (Lee et al., 2019) Dense Retr.+Transformer ICT+BERT 32.6 31.6 - 330m”，作者年份留证据不入 canonical_name；P006_M016 | “T5(Roberts et al., 2020,同期工作)” → “T5” | PDF p.6 §4.2 原文“we compare to concurrent work which fine-tunes T5 for Open-QA (Roberts et al., 2020).”，p.7 Table 1 列“T5 (base)/(large)/(11b) (Roberts et al., 2020)”，去除作者年份与“同期工作”括注；P006_M017 | “稀疏检索基线系统(DrQA / HardEM / GraphRetriever / PathRetriever)” → “Sparse Retrieval Baseline Systems (DrQA / HardEM / GraphRetriever / PathRetriever)” | PDF p.6 §4.2 原文“Many approaches use non-learned heuristic retrieval… Approaches such as DrQA (Chen et al., 2017), HardEM (Min et al., 2019a), GraphRetriever (Min et al., 2019b), and PathRetriever (Asai et al., 2019) in Table 1 are in this category.”，中文“稀疏检索基线系统”译写为英文并保留四系统括注；P006_M018 | “CC-News 语料” → “CC-News Corpus” | PDF p.7 §4.3 原文“(2) CC-News, our reproduction of the corpus of English news proposed by Liu et al. (2019).”，中文“语料”改为 Corpus。处置=CONFIRMED + FIX：按上述 3 项保留、15 项改名修正 canonical_name，完整覆盖 18 个实体；不拆分工作表记录；M017 多系统合并命名、M018 为语料/数据集类实体的跨对象限制已在备注说明，供后续结构化应用评估。
```

### B.54 review_item:P006_REV022（category_missing）

```
对象=P006_M001（review_item:P006_REV022）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.1 §1 原文“we propose a novel framework, Retrieval-Augmented Language Model (REALM) pre-training, which augments language model pre-training algorithms with a latent knowledge retriever over a large corpus such as Wikipedia”，p.4 Figure 2 图注“The overall framework of REALM.”；功能=检索器（θ）与知识增强编码器（φ）联合预训练的端到端检索增强语言模型框架；处置=method_category由Other改为System_Architecture；理由=PDF 明确称其为 framework / overall framework，属端到端系统架构（与 W1 P002 RAG 归 System_Architecture 口径一致）。
```

### B.55 review_item:P006_REV023（category_missing）

```
对象=P006_M002（review_item:P006_REV023）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.3 §3.2 原文“the two key components: the neural knowledge retriever, which models p(z | x), and the knowledge-augmented encoder…”，同页“The retriever is defined using a dense inner product model: p(z | x) = exp f(x, z) / Σz′ exp f(x, z′)”，并述“We implement the embedding functions using BERT-style Transformers (Devlin et al., 2018).”；功能=以 BERT 式双塔嵌入与内积打分建模 p(z | x) 的可学习稠密神经检索器；处置=method_category由Other改为Retrieval_Model；理由=PDF 明确其为可训练的稠密检索模型组件，区别于推理用 MIPS 检索算法（M009）与总体框架（M001）。
```

### B.56 review_item:P006_REV024（category_missing）

```
对象=P006_M003（review_item:P006_REV024）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.3 §3.2 小标题及原文“Knowledge-Augmented Encoder Given an input x and a retrieved document z, the knowledge-augmented encoder defines p(y | z, x). We join x and z into a single sequence…”，p.5 §3.4 原文“For the knowledge-augmented encoder, we warm-start it with BERT pre-training—specifically, the uncased BERT-base model (12 layers, 768 hidden units, 12 attention heads).”；功能=以 BERT 为骨干、拼接问题与检索文档表示并计算答案分布 p(y | z, x) 的编码器/回答模型；处置=method_category由Other改为Language_Model；理由=与 W1 将 BART-large 生成器归 Language_Model 口径一致：它是由预训练语言模型骨干构成、输出词/跨度分布的编码-生成组件，不是检索模型或系统框架。
```

### B.57 review_item:P006_REV025（category_missing）

```
对象=P006_M004（review_item:P006_REV025）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.4 §3.3 小标题“Implementing asynchronous MIPS refreshes”及原文“Our solution is to ‘refresh’ the index by asynchronously re-embedding and re-indexing all documents every several hundred training steps.”，p.5 Figure 3 图注“REALM pre-training with asynchronous MIPS refreshes”；功能=预训练期间由后台作业异步重嵌入并重建 MIPS 索引、缓解索引 stale 的训练期索引维护策略；处置=method_category由Other改为Training_Strategy；理由=PDF 将其置于 §3.3 Training 作为训练期流程，不是索引构建工具（Index_Tool）、损失函数或输入预处理。
```

### B.58 review_item:P006_REV026（category_missing）

```
对象=P006_M005（review_item:P006_REV026）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.5 §3.4 原文“Salient span masking During REALM pre-training, we want to focus on examples x that require world knowledge to predict the masked tokens… We use a BERT-based tagger trained on CoNLL-2003 data (Sang & De Meulder, 2003) to identify named entities, and a regular expression to identify dates. We select and mask one of these salient spans within a sentence for the masked language modeling task.”；功能=预训练输入构造时对命名实体/日期等显著片段进行选择与掩码的样本预处理策略；处置=method_category由Other改为Data_Preprocessing；理由=它作用于训练输入文本的掩码构造（依赖 NER/正则识别显著片段），属数据预处理；MLM 损失函数另单列为 M013。
```

### B.59 review_item:P006_REV028（category_missing）

```
对象=P006_M007（review_item:P006_REV028）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.5 §3.4 原文“Prohibiting trivial retrievals If the pre-training corpus X and the knowledge corpus Z are the same, there exists a trivial retrieval candidate z that is too informative: if the masked sentence x comes from document z, the knowledge augmented encoder can trivially predict y by looking at the unmasked version of x in z… For this reason, we exclude this trivial candidate during pre-training.”；功能=预训练时排除来自源文档的平凡检索候选、防止检索器走捷径的归纳偏置策略；处置=method_category由Other改为Training_Strategy；理由=它在预训练过程中约束候选排除与训练信号，属训练策略而非数据格式预处理或损失函数。
```

### B.60 review_item:P006_REV029（category_missing）

```
对象=P006_M008（review_item:P006_REV029）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.3 §3.2 原文“We implement the embedding functions using BERT-style Transformers (Devlin et al., 2018).”，p.7 Table 1/Table 2 列 BERT 基线；功能=作为嵌入函数与编码器骨干的既有预训练语言模型 BERT；处置=method_category由Other改为Language_Model；理由=BERT 是预训练语言模型专名，归 Language_Model 最贴切。
```

### B.61 review_item:P006_REV030（category_missing）

```
对象=P006_M009（review_item:P006_REV030）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.2 §1 原文“selection of the best documents can be formulated as Maximum Inner Product Search (MIPS).”，p.4 §3.3 原文“we can employ Maximum Inner Product Search (MIPS) algorithms to find the approximate top k documents, using running time and storage space that scale sub-linearly with the number of documents (Ram & Gray, 2012)”；功能=以最大内积搜索近似召回 top-k 文档的检索算法；处置=method_category由Other改为Retrieval_Algorithm；理由=PDF 明确称其为 MIPS algorithms，属检索算法（与可训练稠密检索模型 M002 区分）。
```

### B.62 review_item:P006_REV031（category_missing）

```
对象=P006_M010（review_item:P006_REV031）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.5 §3.4 原文“To avoid this cold-start problem, we warm-start Embedinput and Embeddoc using a simple training objective known as the Inverse Cloze Task (ICT) where, given a sentence, the model is trained to retrieve the document where that sentence came from.”，p.6 §4.2“the retrievers for both REALM pretraining and ORQA are initialized using the Inverse Cloze Task, described in Section 3.4”；功能=用于检索器嵌入热启动的逆完形填空训练目标（给定句子检索其来源文档）；处置=method_category由Other改为Loss_Function；理由=PDF 明确称其为 simple training objective，与 W1 将“隐变量文档+负边缘对数似然训练目标”归 Loss_Function 的口径一致。
```

### B.63 review_item:P006_REV032（category_missing）

```
对象=P006_M011（review_item:P006_REV032）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.5 §3.4 原文“For the knowledge-augmented encoder, we warm-start it with BERT pre-training—specifically, the uncased BERT-base model (12 layers, 768 hidden units, 12 attention heads).”；功能=用于初始化知识增强编码器的 BERT-base uncased 预训练语言模型权重；处置=method_category由Other改为Language_Model；理由=它指具体的预训练语言模型检查点/权重（uncased BERT-base），归 Language_Model。
```

### B.64 review_item:P006_REV033（category_missing）

```
对象=P006_M012（review_item:P006_REV033）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.5 §3.4 原文“We use a BERT-based tagger trained on CoNLL-2003 data (Sang & De Meulder, 2003) to identify named entities, and a regular expression to identify dates. We select and mask one of these salient spans within a sentence for the masked language modeling task.”；功能=用于在预训练输入中选择显著片段（命名实体/日期）的 CoNLL-2003 NER 标注器；处置=method_category由Other改为Data_Preprocessing；理由=它服务于显著片段掩码的数据预处理步骤（识别待掩码片段），不是检索/语言模型或训练目标。
```

### B.65 review_item:P006_REV034（category_missing）

```
对象=P006_M013（review_item:P006_REV034）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.3–4 §3.2 原文“To do so, we use the same masked language modeling (MLM) loss as in Devlin et al. (2018)”，并给出损失 Jx；功能=REALM 预训练阶段预测被掩码 token 的 Masked Language Modeling 损失函数；处置=method_category由Other改为Loss_Function；理由=PDF 明确称其为 MLM loss，属损失函数。
```

### B.66 review_item:P006_REV036（category_missing）

```
对象=P006_M015（review_item:P006_REV036）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.6 §4.2 原文“Some recent approaches have proposed to implement learnable retrieval using a MIPS index. ORQA (Lee et al., 2019) formulates Open-QA using a similar latent variable model”，p.7 Table 1 列“ORQA (Lee et al., 2019) Dense Retr.+Transformer ICT+BERT 32.6 31.6 - 330m”，p.7 §4.5“the most direct comparison with REALM is ORQA (Lee et al., 2019)”；功能=作为主要对比基线的 ORQA 检索增强 Open-QA 系统（潜在变量模型形式的端到端系统）；处置=method_category由Other改为System_Architecture；理由=ORQA 是整体系统/模型框架（与 W1 将 GraphRAG/LightRAG/RAPTOR 归 System_Architecture 一致），不是单一组件。
```

### B.67 review_item:P006_REV037（category_missing）

```
对象=P006_M016（review_item:P006_REV037）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.6 §4.2 原文“we compare to concurrent work which fine-tunes T5 for Open-QA (Roberts et al., 2020).”，p.7 Table 1 列“T5 (base) (Roberts et al., 2020)… T5 (large)… T5 (11b) (Roberts et al., 2020)”，p.7 §4.5 原文“the generative Open-QA systems based on T5 are surprisingly powerful, with the largest T5-11B model outperforming the previous best Open-QA system”；功能=作为生成式 Open-QA 对比基线的 T5 预训练 seq2seq 语言模型；处置=method_category由Other改为Language_Model；理由=PDF 明确其为 T5（Transformer Seq2Seq 语言模型），归 Language_Model。
```

### B.68 review_item:P007_REV001（self_named_entities）

```
对象=review_item:P007_REV001（paper_id=P007；Zotero PDF《Asai 等 - 2024 - SELF-RAG LEARNING TO RETRIEVE, GENERATE, AND CRITIQUE THROUGH SELF-REFLECTION.pdf》）；告警=self_named_entities：21 个 Method 的 canonical_name 直接取自抽取产物 name，未与参考图谱对齐（本篇无人图谱），15 个含中文描述、14 个已补英文别名（共 27 条）；PDF p.1–9、p.18–19（§1 Introduction、§3、§3.2.1–3.2.2、§3.3、§4.1、§4.3、Appendix A.3、B.1–B.2）已复核。保留组（5）：P007_M010“Llama2(7B / 13B)”见 p.7 §4.3 原文“We use Llama2 7B and 13B (Touvron et al., 2023) as our generator base LM, and we use Llama2 7B as our base critic LM.”，模型名与规模清楚；P007_M013“vLLM”见 p.7 §4.3 原文“We speed up inference using vllm (Kwon et al., 2023).”，产品专名（论文小写排版）准确；P007_M014“DeepSpeed Stage 3”见 p.19 Appendix B.1 原文“We use Deepspeed stage 3 (Rajbhandari et al., 2020) to conduct multi-GPU distributed training, with training precision Bfloat16 enabled.”，专名准确；P007_M016“spaCy”见 p.18 Appendix A.3 原文“We then split output sentences using Spacy.”（脚注 https://spacy.io/），标准产品名 spaCy 准确；P007_M017“Google Programmable Search”见 p.19 Appendix B.2 原文“For bio generation and open-domain QA tasks, we additionally retrieve five documents using Google Programmable Search and search documents from English Wikipedia.”，专名准确。修正组（16）：P007_M001 | “SELF-RAG 框架(Self-Reflective Retrieval-Augmented Generation)” → “SELF-RAG (Self-Reflective Retrieval-Augmented Generation)” | PDF p.1 §1“This work introduces Self-Reflective Retrieval-augmented Generation (SELF-RAG)”及 p.3 §3“We introduce Self-Reflective Retrieval-Augmented Generation (SELF-RAG)… SELF-RAG is a framework that enhances the quality and factuality of an LLM through retrieval and self-reflection”，去除中文“框架”，统一为“缩写 (全称)”；P007_M002 | “Reflection tokens(四类反思 token:Retrieve / IsREL / IsSup / IsUse)” → “Reflection Tokens” | PDF p.1 原文“special tokens, called reflection tokens”，p.3 Table 1 图注“Four types of reflection tokens used in SELF-RAG. Each type uses several tokens to represent its output values.”，去除中文与四类枚举括注（类型列表留证据说明）；P007_M003 | “Reflection tokens 作为 next-token 预测统一进生成过程” → “Unified Next-Token Prediction of Reflection Tokens” | PDF p.2 §1 原文“SELF-RAG trains an arbitrary LM to generate text with reflection tokens by unifying them as the next token prediction from the expanded model vocabulary.”，p.4 §3“SELF-RAG enables an arbitrary LM to generate text with reflection tokens by unifying them as next token predictions from the expanded model vocabulary (i.e., the original vocabulary plus reflection tokens).”，改为英文术语式名称；P007_M004 | “Critic 模型 C 的 GPT-4 蒸馏训练” → “GPT-4 Distillation for Critic Model C” | PDF p.4 §3.2.1 小标题“TRAINING THE CRITIC MODEL”及原文“we create supervised data by prompting GPT-4 to generate reflection tokens and then distill their knowledge into an in-house C.”，改为英文术语式名称；P007_M005 | “Generator 的离线数据增强训练” → “Offline Data Augmentation for Generator Training” | PDF p.4 §3 原文“Using the critic model, we update the training corpus by inserting reflection tokens into task outputs offline. Subsequently, we train the final generator model (M) using the conventional LM objective (Section 3.2.2)”，p.5 §3.2.2“TRAINING THE GENERATOR MODEL”，改为英文术语式名称；P007_M006 | “带阈值的自适应检索” → “Adaptive Retrieval with Threshold” | PDF p.5–6 §3.3 原文“Adaptive retrieval with threshold. SELF-RAG dynamically decides when to retrieve text passages by predicting Retrieve. Alternatively, our framework allows a threshold to be set. Specifically, if the probability of generating the Retrieve =Yes token normalized over all output tokens in Retrieve surpasses a designated threshold, we trigger retrieval”，与原文术语一致；P007_M007 | “Segment 级 beam search + critique 加权打分” → “Segment-level Beam Search with Critique Scoring” | PDF p.6 §3.3 原文“We conduct a segment-level beam search (with the beam size=B) to obtain the top-B segment continuations at each timestamp t, and return the best sequence at the end of generation. The score of each segment yt with respect to passage d is updated with a critic score S that is the linear weighted sum of the normalized probability of each Critique token type.”，改为英文术语式名称；P007_M008 | “训练数据的上/下采样平衡” → “Training Data Down/Up-sampling” | PDF p.18 Appendix A.3 原文“To avoid the dominance of certain reflection tokens in training data, we down-sample training instances. In particular, we down-sample and discard 50% of the instances without any retrieval tokens…”及“We, therefore, up-sample some instances with the ISREL =Irrelevant token for the QA dataset.”，改为英文术语式名称；P007_M009 | “推理时可定制行为(软权重 / 硬约束)” → “Inference-time Behavior Customization (Soft Weights / Hard Constraints)” | PDF p.5 §3.2.2 原文“enabling the use of a soft re-ranking mechanism or hard constraints at inference”，p.6 §3.3 原文“we can set a weight term for the ISSUP score higher, while relatively lowering weights for other aspects. Alternatively, we could further enforce hard constraints during decoding using Critique”，中文改英文并保留软权重/硬约束括注；P007_M011 | “Contriever-MS MARCO(检索器 R)” → “Contriever-MS MARCO” | PDF p.7 §4.3 原文“For the retriever model R, we use off-the-shelf Contriever-MS MARCO (Izacard et al., 2022a) by default and retrieve up to ten documents for each input.”，去除中文“检索器 R”；P007_M012 | “GPT-4(OpenAI 2023)” → “GPT-4” | PDF p.2 §1 原文“(i.e., GPT-4; OpenAI 2023)”、p.4 §3.2.1“A state-of-the-art LLM like GPT-4 (OpenAI, 2023) can be effectively used to generate such feedback”，作者年份留证据不入 canonical_name；P007_M015 | “A100 80GB 与 Quadro RTX 6000(硬件)” → “A100 80GB / Quadro RTX 6000” | PDF p.19 Appendix B.1 原文“We use 4 Nvidia A100 with 80GB memory to train our models.”及“We run inference of our trained models using 1-2 Quadro RTX 6000 GPUs with 24GB memory.”，去除中文“与”和“(硬件)”，改用“/”连接；P007_M018 | “FactScore / MAUVE / citation precision-recall(评测工具)” → “FactScore / MAUVE / Citation Precision-Recall” | PDF p.6 §4.1 原文“We use FactScore (Min et al., 2023) to evaluate biographies, and we use official metrics of correctness (str-em), fluency based on MAUVE (Pillutla et al., 2021), and citation precision and recall (Gao et al., 2023) for ASQA.”，p.8 Table 2 图注列 FS/em/rg/mau/prec/rec 释义，去除中文“(评测工具)”并规范大小写；P007_M019 | “2018 English Wikipedia 官方向量” → “2018 English Wikipedia Embeddings” | PDF p.19 Appendix B.2 原文“By default, we use Contriever-MS MARCO to retrieve the top five documents from Wikipedia, and use official Wikipedia embeddings based on 2018 English Wikipedia.”，中文短语改写为英文术语；P007_M020 | “标准 next-token 语言建模目标” → “Standard Next-Token Language Modeling Objective” | PDF p.5 §3.2.2 原文“Generator learning. We train the generator model M by training on the curated corpus augmented with reflection tokens Dgen using the standard next token objective: max E(x,y,r)∼Dgen log pM(y, r|x). (2)”，p.4“train the final generator model (M) using the conventional LM objective”，改为英文术语式名称；P007_M021 | “GTR-XXL 提供的 ASQA top-5 文档” → “ASQA Top-5 Documents from GTR-XXL” | PDF p.7 §4.3 原文“for ASQA, we use the author-provided top 5 documents by GTR-XXL (Ni et al., 2022) across all baselines for a fair comparison.”，改为英文术语式名称。处置=CONFIRMED + FIX：按上述 5 项保留、16 项改名修正 canonical_name，完整覆盖 21 个实体；不拆分工作表记录；M018 多指标合并命名、M019/M021 数据资源类实体的跨对象限制已在备注说明，供后续结构化应用评估。
```

### B.69 review_item:P007_REV016（category_missing）

```
对象=P007_M001（review_item:P007_REV016）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.3 §3 原文“SELF-RAG is a framework that enhances the quality and factuality of an LLM through retrieval and self-reflection, without sacrificing LLM’s original creativity and versatility.”，p.1 §1“This work introduces Self-Reflective Retrieval-augmented Generation (SELF-RAG) to improve an LLM’s generation quality… via on-demand retrieval and self-reflection.”；功能=检索增强与自我反思相结合的端到端 SELF-RAG 框架；处置=method_category由Other改为System_Architecture；理由=PDF 明确称其为 framework，属总体系统/框架架构（与 W1 将 RAG/HippoRAG 等框架归 System_Architecture 一致）。
```

### B.70 review_item:P007_REV018（category_missing）

```
对象=P007_M003（review_item:P007_REV018）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.2 §1 原文“SELF-RAG trains an arbitrary LM to generate text with reflection tokens by unifying them as the next token prediction from the expanded model vocabulary.”，p.4 §3“SELF-RAG enables an arbitrary LM to generate text with reflection tokens by unifying them as next token predictions from the expanded model vocabulary (i.e., the original vocabulary plus reflection tokens).”；功能=将反思 token 并入词表、作为 next-token 预测统一进 LM 训练与生成流程的方法；处置=method_category由Other改为Training_Strategy；理由=其核心是把控制 token 统一为 next-token 预测的训练/生成方式，属训练策略而非独立语言模型或系统框架。
```

### B.71 review_item:P007_REV019（category_missing）

```
对象=P007_M004（review_item:P007_REV019）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.4 §3.2.1 小标题“TRAINING THE CRITIC MODEL”及原文“we create supervised data by prompting GPT-4 to generate reflection tokens and then distill their knowledge into an in-house C.”，并述批评模型 C 与 GPT-4 预测一致性超过 90%（p.5）；功能=用 GPT-4 生成反思 token 监督数据并蒸馏训练本地 Critic 模型 C 的训练流程；处置=method_category由Other改为Training_Strategy；理由=对象是 Critic 模型的训练方式（GPT-4 蒸馏），属训练策略；它不是独立的语言模型实体（C 的训练数据与流程），也非数据预处理。
```

### B.72 review_item:P007_REV020（category_missing）

```
对象=P007_M005（review_item:P007_REV020）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.4 §3 原文“Using the critic model, we update the training corpus by inserting reflection tokens into task outputs offline. Subsequently, we train the final generator model (M) using the conventional LM objective (Section 3.2.2)”，p.5 §3.2.2“Data collection for generator. Given an input-output pair (x, y), we augment the training data using the critic model C…”；功能=用 Critic 离线把反思 token 插入任务输出、构建增强训练语料 Dgen 的数据增强/预处理步骤；处置=method_category由Other改为Data_Preprocessing；理由=这是训练语料层面的离线增强与数据构造（与 W1 将语料/数据构造步骤归 Data_Preprocessing 一致），不是损失函数或模型本身。
```

### B.73 review_item:P007_REV021（category_missing）

```
对象=P007_M006（review_item:P007_REV021）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.5–6 §3.3 原文“Adaptive retrieval with threshold. SELF-RAG dynamically decides when to retrieve text passages by predicting Retrieve. Alternatively, our framework allows a threshold to be set. Specifically, if the probability of generating the Retrieve =Yes token normalized over all output tokens in Retrieve surpasses a designated threshold, we trigger retrieval”；p.7 §4.3“we set the retrieval threshold to 0.2 for most tasks and to 0 for ALCE”；功能=按 Retrieve 概率阈值自适应决定何时触发检索的检索决策策略；处置=method_category由Other改为Retrieval_Algorithm；理由=它决定检索触发时机与检索调用策略，属检索算法/策略（类似 W1 将检索触发/图扩展策略归 Retrieval_Algorithm），不是检索模型或系统框架。
```

### B.74 review_item:P007_REV023（category_missing）

```
对象=P007_M008（review_item:P007_REV023）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.18 Appendix A.3 原文“To avoid the dominance of certain reflection tokens in training data, we down-sample training instances. In particular, we down-sample and discard 50% of the instances without any retrieval tokens…”及“We, therefore, up-sample some instances with the ISREL =Irrelevant token for the QA dataset.”；功能=对训练实例做上/下采样以平衡反思 token 分布的训练数据构造步骤；处置=method_category由Other改为Data_Preprocessing；理由=作用于训练数据集分布调整（采样/过滤），属数据预处理，不是损失函数、模型或训练优化策略。
```

### B.75 review_item:P007_REV025（category_missing）

```
对象=P007_M010（review_item:P007_REV025）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.7 §4.3 原文“We use Llama2 7B and 13B (Touvron et al., 2023) as our generator base LM, and we use Llama2 7B as our base critic LM.”，p.5 §3.2.1“i.e., Llama 2-7B; Touvron et al. 2023”；功能=作为生成器与批评器基座模型的 Llama2（7B/13B）预训练语言模型；处置=method_category由Other改为Language_Model；理由=PDF 明确称其为 generator base LM / base critic LM，属语言模型。
```

### B.76 review_item:P007_REV026（category_missing）

```
对象=P007_M011（review_item:P007_REV026）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.7 §4.3 原文“For the retriever model R, we use off-the-shelf Contriever-MS MARCO (Izacard et al., 2022a) by default and retrieve up to ten documents for each input.”，p.19 Appendix B.2“By default, we use Contriever-MS MARCO to retrieve the top five documents from Wikipedia”；功能=默认的稠密检索器模型 R（Contriever-MS MARCO）；处置=method_category由Other改为Retrieval_Model；理由=PDF 明确称其为 retriever model R，属检索模型（区别于检索触发策略 M006）。
```

### B.77 review_item:P007_REV027（category_missing）

```
对象=P007_M012（review_item:P007_REV027）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.2 §1 原文“(i.e., GPT-4; OpenAI 2023)”，p.4 §3.2.1 原文“A state-of-the-art LLM like GPT-4 (OpenAI, 2023) can be effectively used to generate such feedback (Liu et al., 2023b).”；功能=用于生成反思 token 监督数据的大语言模型 GPT-4；处置=method_category由Other改为Language_Model；理由=PDF 明确其为 state-of-the-art LLM，属语言模型。
```

### B.78 review_item:P007_REV029（category_missing）

```
对象=P007_M014（review_item:P007_REV029）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.19 Appendix B.1 原文“We use Deepspeed stage 3 (Rajbhandari et al., 2020) to conduct multi-GPU distributed training, with training precision Bfloat16 enabled.”；功能=使用 DeepSpeed Stage 3 进行多 GPU 分布式训练的训练技术/框架；处置=method_category由Other改为Training_Strategy；理由=PDF 明确其用于 distributed training，属训练策略/训练框架（与 W1 将 Fairseq 训练框架与混合精度训练归 Training_Strategy 一致）。
```

### B.79 review_item:P007_REV035（category_missing）

```
对象=P007_M020（review_item:P007_REV035）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.5 §3.2.2 原文“Generator learning. We train the generator model M by training on the curated corpus augmented with reflection tokens Dgen using the standard next token objective: max E(x,y,r)∼Dgen log pM(y, r|x). (2)”，p.4“train the final generator model (M) using the conventional LM objective”；功能=生成器训练所用的标准 next-token 语言建模目标（式 2）；处置=method_category由Other改为Loss_Function；理由=PDF 明确其为 next token objective / conventional LM objective，属损失函数/训练目标（与 W1 将训练目标归 Loss_Function 口径一致）。
```

### B.80 review_item:P008_REV029（category_missing）

```
对象=P008_M001（review_item:P008_REV029）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.3 §1 原文“A Holistic Framework of GraphRAG: We propose a holistic framework of GraphRAG consisting of five key components: query processor, retriever, organizer, generator, and graph data source.”，p.5 §2 原文“Figure 3: A holistic framework of GraphRAG and representative techniques for its key components.”；功能=综述提出的 GraphRAG 五组件总体框架（查询处理器、检索器、组织器、生成器、图数据源）；处置=method_category由Other改为System_Architecture；理由=PDF 明确称其为 holistic framework，属系统架构（与 W1 将 GraphRAG 等框架归 System_Architecture 一致）。
```

### B.81 review_item:P009_REV001（self_named_entities）

```
对象=review_item:P009_REV001（paper_id=P009；Zotero PDF《Izacard和Grave - 2021 - Leveraging Passage Retrieval with Generative Models for Open Domain Question Answering.pdf》，印刷页 874–880）；告警=self_named_entities：10 个 Method 实体的 canonical_name 直接取自抽取产物 name，未与任何参考图谱对齐（本篇无人图谱）；其中 3 个含中文描述，3 个已补英文别名（共 7 条）。PDF p.1–5（§1 Introduction、§3 Method、§4 Experiments、Figure 2/3、Table 1/2）已逐一复核。保留组（6）：P009_M005“T5”见 p.4（印刷页 877）§4 原文“We initialize our models with the pretrained T5 models (Raffel et al., 2020), available in the HuggingFace Transformers library.”及 p.3 §3“pretrained on unsupervised data, such as T5 or BART”，模型专名准确；P009_M006“DPR”见 p.3（印刷页 876）§3 原文“In DPR, passages and questions are represented as dense vector representations, computed using two BERT networks.”及 Table 1 行“DPR (Karpukhin et al., 2020)”，论文使用该缩写，保留；P009_M007“BM25 / Apache Lucene”见 p.3 §3 原文“we consider two methods: BM25 (Robertson et al., 1995) and DPR (Karpukhin et al., 2020). … We use the implementation from Apache Lucene1 with default parameters”，两名称均见于原文且 aliases 已含“BM25”“Apache Lucene”，但该实体混合检索算法与实现库，保留并注明供后续拆分评估；P009_M008“FAISS”见 p.3 §3 原文“Retrieval is performed using approximate nearest neighbors with the FAISS library.”（脚注 github.com/facebookresearch/faiss），工具专名准确；P009_M009“Adam”见 p.4 §4 原文“We fine-tune the models on each dataset independently, using Adam (Kingma and Ba, 2014) with a constant learning rate of 10−4 and a dropout rate of 10%.”，优化器专名准确；P009_M010“HuggingFace Transformers”见 p.4 §4 原文“available in the HuggingFace Transformers library.”（脚注 github.com/huggingface/transformers），库名准确。修正组（4，字段=canonical_name）：P009_M001 | “Fusion-in-Decoder (FiD)” → “Fusion-in-Decoder” | PDF p.3 §3 原文“The model thus performs evidence fusion in the decoder only, and we refer to it as Fusion-in-Decoder.”及 p.2 Figure 2 图注“Architecture of the Fusion-in-Decoder method.”；PDF 全文未出现“FiD”缩写（全文检索 0 次），去除原文未出现的括注缩写，aliases 中“Fusion-in-Decoder”“FiD”保持不变；P009_M002 | “段落独立编码 / 联合解码” → “Passage-Independent Encoding / Joint Decoding” | PDF p.3 §3 原文“By processing passages independently in the encoder, but jointly in the decoder, this method differs from Min et al. (2020) and Lewis et al. (2020b).”及“Processing passages independently in the encoder allows to scale to large number of contexts… processing passages jointly in the decoder allows to better aggregate evidence from multiple passages.”，中文描述改写为对应英文术语；该实体与 M001 Fusion-in-Decoder 描述同一机制，合并须改 alias 表、本层不改关系；P009_M003 | “特殊标记 question:/title:/context” → “Special Tokens question:/title:/context” | PDF p.3 §3 原文“We add special tokens question:, title: and context: before the question, title and text of each passage.”，中文“特殊标记”改写为 Special Tokens 并保留原标记名；P009_M004 | “少量段落训练 + 100 段落微调” → “Fewer-Passage Training + 100-Passage Finetuning” | PDF p.5（印刷页 878）§4 原文“To reduce the training computational budget, a simple solution consists in training the model with fewer passages. … Further, we propose to finetune the previous models using 100 passages for 1000 steps.”及 Table 2 标题“Performance depending on the number of passages used during training.”，中文描述改写为对应英文术语。处置=CONFIRMED + FIX：按上述 6 项保留、4 项改名修正 canonical_name，完整覆盖 10 个实体；不拆分工作表记录；M007 混合算法/实现库、M002 与 M001 同机制已在备注说明，供后续结构化应用评估。
```

### B.82 review_item:P009_REV005（category_missing）

```
对象=P009_M001（review_item:P009_REV005）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.2 Figure 2 图注“Architecture of the Fusion-in-Decoder method.”，p.3（印刷页 876）§3 原文“The model thus performs evidence fusion in the decoder only, and we refer to it as Fusion-in-Decoder.”及 p.1 Abstract“sequence-to-sequence models offers a flexible framework to efficiently aggregate and combine evidence from multiple passages.”；功能=检索支持段落分别经编码器独立编码、由解码器联合注意力融合多段证据并生成答案的端到端检索增强开放域 QA 框架；处置=method_category由Other改为System_Architecture；理由=PDF 明确其为 Fusion-in-Decoder 完整模型架构/端到端框架（检索+编码器+解码器生成），与 W1 将 RAG、REALM、HippoRAG、SELF-RAG 等总体 RAG 框架归 System_Architecture 口径一致；不是单一损失、数据预处理或独立模型组件。
```

### B.83 review_item:P009_REV006（category_missing）

```
对象=P009_M002（review_item:P009_REV006）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.3（印刷页 876）§3 原文“By processing passages independently in the encoder, but jointly in the decoder, this method differs from Min et al. (2020) and Lewis et al. (2020b). … The model thus performs evidence fusion in the decoder only, and we refer to it as Fusion-in-Decoder.”，同页“processing passages jointly in the decoder allows to better aggregate evidence from multiple passages.”；功能=在解码器端对多个独立编码段落的表示做联合注意力并融合证据的融合机制（编码器独立/解码器联合）；处置=method_category由Other改为Fusion_Method；理由=PDF 明示其核心是在解码器端进行多段落证据融合（evidence fusion in the decoder），属融合多路检索段落信息的融合方法，与 W1 将 Hybrid RAG、Uncertainty Ensemble 等融合策略归 Fusion_Method 口径一致；备注=该实体与 M001 Fusion-in-Decoder 为同一机制的不同表述，后续评估是否合并（须改 alias 表，本层不做）。
```

### B.84 review_item:P009_REV007（category_missing）

```
对象=P009_M003（review_item:P009_REV007）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.3（印刷页 876）§3 原文“More precisely, each retrieved passage and its title are concatenated with the question, and processed independently from other passages by the encoder. We add special tokens question:, title: and context: before the question, title and text of each passage.”；功能=将问题、段落标题、段落正文按 question:/title:/context: 模板拼接并插入特殊标记的模型输入预处理格式；处置=method_category由Other改为Data_Preprocessing；理由=PDF 描述的是段落输入送入编码器前的文本拼接与特殊标记模板，属数据/输入预处理步骤（与 W1 将 chunk、抽取流程、采样、输入构造等归 Data_Preprocessing 口径一致），不是模型、索引或训练策略本身。
```

### B.85 review_item:P009_REV008（category_missing）

```
对象=P009_M004（review_item:P009_REV008）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.5（印刷页 878）§4 原文“To reduce the training computational budget, a simple solution consists in training the model with fewer passages. In Table 2, we report the performance obtained by training with different numbers of passages, while testing with 100 passages. … Further, we propose to finetune the previous models using 100 passages for 1000 steps.”及 Table 2 标题“Performance depending on the number of passages used during training.”；功能=先用较少段落训练、再在 100 段落上微调 1000 步以降低训练计算开销的两阶段训练/微调策略；处置=method_category由Other改为Training_Strategy；理由=PDF 明确其为降低训练成本的分阶段训练与微调方案，属训练策略（与 W1 将训练流程/训练配置类实体归 Training_Strategy 口径一致），不是数据预处理或损失函数。
```

### B.86 review_item:P009_REV009（category_missing）

```
对象=P009_M005（review_item:P009_REV009）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.4（印刷页 877）§4 原文“We initialize our models with the pretrained T5 models (Raffel et al., 2020), available in the HuggingFace Transformers library.4 We consider two model sizes, base and large, containing respectively 220M and 770M parameters.”，p.3 §3 原文“based on a sequence-to-sequence network, pretrained on unsupervised data, such as T5 or BART (Raffel et al., 2020; Lewis et al., 2020a).”；功能=作为生成模型初始化骨干的预训练序列到序列语言模型（base/large 两规模）；处置=method_category由Other改为Language_Model；理由=T5 是预训练语言模型骨干，PDF 明确以其初始化生成模型（与 W1 将 T5、GPT-4、BART-large 等归 Language_Model 口径一致），不是检索模型或训练策略。
```

### B.87 review_item:P009_REV010（category_missing）

```
对象=P009_M006（review_item:P009_REV010）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.3（印刷页 876）§3 原文“In DPR, passages and questions are represented as dense vector representations, computed using two BERT networks. The ranking function is the dot product between the query and passage representations. Retrieval is performed using approximate nearest neighbors with the FAISS library.”，Table 1 行“DPR (Karpukhin et al., 2020)”；功能=将问题与段落分别编码为稠密向量并以点积打分的双塔稠密检索模型，用于召回支持段落；处置=method_category由Other改为Retrieval_Model；理由=PDF 明确其为稠密双塔神经检索器（dense vector representations + dot product ranking），与 W1 将 DPR、ColBERTv2、Contriever 等归 Retrieval_Model 口径一致；不是检索算法流程、索引库或语言模型。
```

### B.88 review_item:P009_REV012（category_missing）

```
对象=P009_M008（review_item:P009_REV012）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.3（印刷页 876）§3 原文“Retrieval is performed using approximate nearest neighbors with the FAISS library.”（脚注 github.com/facebookresearch/faiss）；功能=用于稠密向量近似最近邻（ANN）检索的向量索引/检索库；处置=method_category由Other改为Index_Tool；理由=FAISS 是向量索引与近似最近邻检索工具库，PDF 明确用于检索执行（与 W1 将 FAISS+HNSW、Elasticsearch 归 Index_Tool 口径一致），不是语言模型、检索模型或训练策略。
```

### B.89 review_item:P009_REV013（category_missing）

```
对象=P009_M009（review_item:P009_REV013）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.4（印刷页 877）§4 原文“We fine-tune the models on each dataset independently, using Adam (Kingma and Ba, 2014) with a constant learning rate of 10−4 and a dropout rate of 10%.”；功能=模型微调阶段使用的优化器及配套学习率设置（constant learning rate 10−4）；处置=method_category由Other改为Training_Strategy；理由=Adam 在此作为训练/微调优化器与学习率等训练配置一起出现，属训练策略（现有枚举无单独优化器类，Training_Strategy 最贴合），不是损失函数（模型训练目标为常规生成似然/负对数似然，另属 Loss_Function 口径）。
```

### B.90 review_item:P010_REV001（self_named_entities）

```
对象=review_item:P010_REV001（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=self_named_entities：11 个 Method 实体的 canonical_name 直接取自抽取产物 name，未与参考图谱对齐（本篇无人图谱）；其中 7 个含中文描述，6 个已补英文别名（共 9 条）。PDF p.1（标题/摘要）、p.3 §2.1 Architecture、p.4 §2.1.1–2.1.2、p.5 §2.2、p.6 §2.2.2、p.8 §2.3–2.4、p.9–10 §2.4.2–2.4.3、p.14 §4.2.1/4.2.3、p.17 Table 3、p.26–27 §6.2.1 均已复核。保留组（3）：P010_M006“Contriever”见 p.4 §2.1.1 原文“Our retriever module is based on the Contriever (Izacard et al., 2022)”，p.2 §1 亦述“based on the Contriever”，专名准确无歧义；P010_M007“T5 / Fusion-in-Decoder”见 p.4 §2.1.2 原文“we rely on the T5 sequence-to-sequence architecture (Raffel et al., 2019). We rely on the Fusion-in-Decoder modification of sequence-to-sequence models”，模型名+改造名与原文一致且别名已含“Fusion-in-Decoder”；P010_M011“AdamW”见 p.14 §4.2.1 原文“We pre-train all our models for 10,000 iterations, using AdamW with a batch size of 64 and a learning rate of 10−4 for the reader and 10−5 for the retriever”，p.35 亦述“We use AdamW with a batch size of 32”，优化器专名准确。修正组（8，字段=canonical_name）：P010_M001 | “ATLAS:检索器与语言模型联合预训练” → “Atlas” | PDF p.1 标题“Atlas: Few-shot Learning with Retrieval Augmented Language Models”及摘要“we present Atlas, a carefully designed and pre-trained retrieval-augmented language model”，p.3 §2.1“Our model is based on two sub-models: the retriever and the language model”，去除全大写与冒号后的中文释义，保留别名 ATLAS；P010_M002 | “四种检索器训练目标(ADist / EMDR$^2$ / LDist / LOOL)” → “Training Objectives for the Retriever (ADist / EMDR2 / LDist / LOOL)” | PDF p.5 §2.2 小节标题“2.2 Training Objectives for the Retriever”及 p.5–7 §2.2.1–2.2.4 小标题“Attention Distillation (ADist)”“End-to-end Training of Multi-Document Reader and Retriever (EMDR2)”“Likelihood Distillation (LDist)”“Leave-one-out Likelihood Distillation (LOOL)”，取原文标题并去除 LaTeX 语法与中文数量词；P010_M003 | “三种预训练 pretext 任务(Prefix LM / MLM / Title-to-section)” → “Pretext Tasks (Prefix Language Modeling / Masked Language Modeling / Title to Section Generation)” | PDF p.8 §2.3 标题“2.3 Pretext Tasks”及 §2.3.1–2.3.3 小标题“Prefix Language Modeling”“Masked Language Modeling”“Title to Section Generation”，去除中文数量词并补全原文任务名；P010_M004 | “高效的检索器微调(Top-100 重排 / 仅查询侧微调)” → “Efficient Retriever Fine-tuning (Re-ranking / Query-side Fine-tuning)” | PDF p.8 §2.4 标题“2.4 Efficient Retriever Fine-tuning”、p.9 §2.4.2“2.4.2 Re-ranking”、p.10 §2.4.3“2.4.3 Query-side Fine-tuning”；p.17 Table 3 行名“Top-100 re-ranking”证明 Top-100 确见原文（非虚构），统一改为对应小节标题的英文名并保留 Top-100 别名；P010_M005 | “用乘积量化压缩索引” → “Index Compression with Product Quantization (PQ)” | PDF p.26 §6.2.1 标题“6.2.1 Index Compression”及 p.27 原文“we explore the effect of Product Quantization (PQ, Jegou et al., 2010), a popular lossy compression technique”，中文描述改为原文术语；P010_M008 | “EMDR$^2$” → “EMDR2” | PDF p.6 §2.2.2 小标题“End-to-end Training of Multi-Document Reader and Retriever (EMDR2)”及 p.7 正文“the EMDR2 loss to train the retriever is”，去除 LaTeX 上标语法、与原文文本一致；P010_M009 | “MoCo 对比损失” → “MoCo Contrastive Loss” | PDF p.4 §2.1.1 原文“The Contriever model is pre-trained using the MoCo contrastive loss (He et al., 2020)”，中文“对比损失”改用原文英文术语；P010_M010 | “CCNet 预处理管线” → “CCNet Pipeline” | PDF p.14 §4.2.3 原文“documents from the 2020-10 common crawl dump, preprocessed with the CCNet pipeline (Wenzek et al., 2020)”，改用原文术语。处置=CONFIRMED + FIX：按上述 3 项保留、8 项改名修正 canonical_name，完整覆盖 11 个实体；不拆分工作表记录；M007 混合 T5 与 FiD 两名称、M004 兼容 Table 3 的 Top-100 表述已在备注说明，供后续结构化应用评估。
```

### B.91 review_item:P010_REV043（category_missing）

```
对象=P010_M001（review_item:P010_REV043；canonical_name=“ATLAS:检索器与语言模型联合预训练”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.1 摘要原文“we present Atlas, a carefully designed and pre-trained retrieval-augmented language model”及 p.3 §2.1 Architecture 原文“Our model is based on two sub-models: the retriever and the language model.”；功能=由稠密检索器与序列到序列语言模型组成、联合预训练的检索增强语言模型整体系统框架；处置=method_category由Other改为System_Architecture；理由=PDF明确其定义是检索器+语言模型双组件协同的完整 Atlas 模型架构，而非单一损失、数据预处理或独立检索/语言模型组件；与既有整体框架归 System_Architecture 口径一致。
```

### B.92 review_item:P010_REV044（category_missing）

```
对象=P010_M002（review_item:P010_REV044；canonical_name=“四种检索器训练目标(ADist / EMDR$^2$ / LDist / LOOL)”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.5 §2.2 Training Objectives for the Retriever 原文“In this section, we discuss four different loss functions to train the retriever jointly with the language model. We consider loss functions that leverage the language model to provide supervisory signal to train the retriever.”，并见 p.5–7 §2.2.1–2.2.4；功能=ADist、EMDR2、LDist、LOOL 四种训练检索器的损失函数/训练目标；处置=method_category由Other改为Loss_Function；理由=PDF明称“four different loss functions to train the retriever”，对象即四类损失目标，与 Loss_Function 口径直接对应。
```

### B.93 review_item:P010_REV045（category_missing）

```
对象=P010_M003（review_item:P010_REV045；canonical_name=“三种预训练 pretext 任务(Prefix LM / MLM / Title-to-section)”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.8 §2.3 Pretext Tasks 原文“In this section, we describe pretext tasks that can be used to jointly pre-train the retriever and the language model using only unsupervised data.”，并见 §2.3.1 Prefix Language Modeling、§2.3.2 Masked Language Modeling、§2.3.3 Title to Section Generation；功能=用无标注数据联合预训练检索器与语言模型的三类自监督 pretext 任务设计；处置=method_category由Other改为Training_Strategy；理由=PDF将其置于预训练阶段作为训练任务/策略设计（决定预训练输入-目标任务形式），不是具体损失公式、独立语言模型或语料清洗步骤；归 Training_Strategy 与“训练/预训练流程与策略”口径一致。
```

### B.94 review_item:P010_REV046（category_missing）

```
对象=P010_M004（review_item:P010_REV046；canonical_name=“高效的检索器微调(Top-100 重排 / 仅查询侧微调)”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.8 §2.4 Efficient Retriever Fine-tuning 原文“In this section, we analyse strategies that might make this process more efficient, alleviating the need to re-compute the embeddings of all the documents too often.”；p.9 §2.4.2 原文“we re-rank 10x more documents than what the language model processes (that is L = 10 × K)”；p.10 §2.4.3 原文“we fix the parameters corresponding to the document encoder, and only train the parameters corresponding to the query encoder”；p.17 Table 3 行名“Top-100 re-ranking”；功能=降低检索器微调时索引重算开销的训练策略（重排与仅查询侧微调）；处置=method_category由Other改为Training_Strategy；理由=PDF明确称其为 efficient retriever fine-tuning strategies，涉及冻结文档编码器/仅训练查询侧、重排更多文档再更新等训练期组件与索引交互策略，属 Training_Strategy。
```

### B.95 review_item:P010_REV047（category_missing）

```
对象=P010_M005（review_item:P010_REV047；canonical_name=“用乘积量化压缩索引”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.26 §6.2.1 Index Compression 原文“Maintaining dense retrieval indices can be memory-intensive, especially as the number of indexed items is scaled.”；p.27 原文“we explore the effect of Product Quantization (PQ, Jegou et al., 2010), a popular lossy compression technique on Atlas-3B’s accuracy”及“the Wikipedia index can be compressed from 49GB to 4GB with negligible drop in retrieval precision and exact match”；功能=用乘积量化对稠密向量索引做有损压缩以降低索引内存占用的索引侧技术；处置=method_category由Other改为Index_Tool；理由=对象作用于检索索引的存储压缩，属索引构建/压缩/检索基础设施技术，与 FAISS+HNSW 等索引技术归 Index_Tool 口径一致；不是检索排序算法、检索/语言模型或语料预处理。
```

### B.96 review_item:P010_REV048（category_missing）

```
对象=P010_M006（review_item:P010_REV048；canonical_name=“Contriever”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.4 §2.1.1 Retriever 原文“Our retriever module is based on the Contriever (Izacard et al., 2022)”，p.2 §1 原文“general-purpose dense retriever using a dual-encoder architecture, based on the Contriever (Izacard et al., 2022)”；功能=基于双编码器架构的稠密检索模型，作为 Atlas 的检索器模块；处置=method_category由Other改为Retrieval_Model；理由=PDF明确其为 dual-encoder dense retriever，属稠密检索模型类，与既有 Contriever→Retrieval_Model 口径一致。
```

### B.97 review_item:P010_REV049（category_missing）

```
对象=P010_M007（review_item:P010_REV049；canonical_name=“T5 / Fusion-in-Decoder”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.4 §2.1.2 Language Model 原文“For the language model, we rely on the T5 sequence-to-sequence architecture (Raffel et al., 2019). We rely on the Fusion-in-Decoder modification of sequence-to-sequence models, and process each document independently in the encoder (Izacard and Grave, 2021a)…”；功能=作为 Atlas 生成语言模型的 T5 预训练 seq2seq 架构及其 Fusion-in-Decoder 改造（段落独立编码、解码器联合注意力）；处置=method_category由Other改为Language_Model；理由=对象在 §2.1.2 Language Model 小节定义，主体是预训练序列到序列语言模型 T5，FiD 为其编码-解码改造；综合归 Language_Model（与 T5/BART 等生成语言模型归 Language_Model 口径一致），非独立损失/训练策略。
```

### B.98 review_item:P010_REV050（category_missing）

```
对象=P010_M008（review_item:P010_REV050；canonical_name=“EMDR$^2$”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.6 §2.2.2 小标题“End-to-end Training of Multi-Document Reader and Retriever (EMDR2)”及 p.7 原文“the EMDR2 loss to train the retriever is …”，并述其“treating retrieved documents as latent variables”；功能=把检索文档视为隐变量、由语言模型似然监督端到端训练检索器的训练目标/损失函数；处置=method_category由Other改为Loss_Function；理由=PDF明称 EMDR2 loss 且作为 §2.2 四类损失之一，属损失函数类。
```

### B.99 review_item:P010_REV051（category_missing）

```
对象=P010_M009（review_item:P010_REV051；canonical_name=“MoCo 对比损失”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.4 §2.1.1 原文“The Contriever model is pre-trained using the MoCo contrastive loss (He et al., 2020)”；功能=用于预训练 Contriever 的 MoCo 对比学习损失函数；处置=method_category由Other改为Loss_Function；理由=PDF明确其为 contrastive loss（对比损失），属损失函数类。
```

### B.100 review_item:P010_REV052（category_missing）

```
对象=P010_M010（review_item:P010_REV052；canonical_name=“CCNet 预处理管线”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.14 §4.2.3 Unlabeled Data Sets 原文“documents from the 2020-10 common crawl dump, preprocessed with the CCNet pipeline (Wenzek et al., 2020). We perform additional document filtering, in a similar fashion to Gopher (Rae et al., 2021).”；功能=对 Common Crawl 语料执行 CCNet 管线预处理与文档过滤的语料清洗/预处理步骤；处置=method_category由Other改为Data_Preprocessing；理由=PDF明确其发生在预训练语料准备阶段（preprocessed with the CCNet pipeline 并追加文档过滤），属 Data_Preprocessing。
```

### B.101 review_item:P010_REV053（category_missing）

```
对象=P010_M011（review_item:P010_REV053；canonical_name=“AdamW”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.14 §4.2.1 Pre-training 原文“We pre-train all our models for 10,000 iterations, using AdamW with a batch size of 64 and a learning rate of 10−4 for the reader and 10−5 for the retriever with linear decay and 1,000 warmup steps.”；p.35 亦述“We use AdamW with a batch size of 32 and a learning rate of 4 × 10−5”；功能=预训练/微调阶段使用的 AdamW 优化器及批大小、学习率、线性衰减与 warmup 配置；处置=method_category由Other改为Training_Strategy；理由=AdamW 在此作为训练优化器与学习率/批大小等训练配置一起出现，现有枚举无单独优化器类，按 Adam 等优化器归 Training_Strategy 口径处理；非损失函数本身。
```

### B.102 review_item:P011_REV001（self_named_entities）

```
对象=review_item:P011_REV001（paper_id=P011；Zotero PDF《He 等 - G-Retriever Retrieval-Augmented Generation for Textual Graph Understanding and Question Answering.pdf》）；告警=self_named_entities：10 个 Method 实体的 canonical_name 直接取自抽取产物 name，未与参考图谱对齐（本篇无人图谱）；其中 6 个含中文描述，7 个已补英文别名（共 8 条）。PDF p.1（标题/摘要）、p.2 §1、p.4 §4、p.5 §4.2、p.6 §5、p.7 §5.3/§5.4、p.8 §5.4/§6.1/§6.2、p.15 Appendix B.1、p.17 Appendix B.4、p.21 Appendix 均已复核。保留组（5）：P011_M004“GraphQA 基准”见 p.4 §4 原文“Our GraphQA represents a comprehensive and diverse benchmark for graph question-answering.”及 p.5 §4.2“The GraphQA benchmark integrates three existing datasets: ExplaGraphs, SceneGraphs, and WebQSP.”，名称准确对应论文基准；P011_M005“SentenceBert”见 p.6 §5.1 原文“Utilizing a pre-trained LM, such as SentenceBert [34]”及 p.8 §6.1“we use SentenceBert [34] as the LM to encode all node and edge attributes”，与 PDF 写法一致；P011_M006“Llama2-7b”见 p.8 §6.1 原文“we use the open-source Llama2-7b [42] as the LLM”及 p.15 Appendix B.1“We use the open-sourced Llama2-7b [42] as the LLM backbone.”，模型名一致；P011_M007“Graph Transformer / GAT”见 p.7 §5.4 原文“specifically using a standard Graph Attention Network (GAT) [43]”与 p.8 §6.1“Graph Transformer [37] as the graph encoder”、p.15 Appendix B.1“We use Graph Transformer [37] as the GNN backbone.”，p.17 Appendix B.4 亦述“In addition to the Graph Transformer [37], we explore other GNNs as the graph encoder, such as GCN [17] and the GAT [43]”，两名均见原文且别名已含二者，保留但备注混合方法描述用 GAT 与实验默认 Graph Transformer，供后续评估是否拆分；P011_M008“LoRA”见 p.8 §6.2 原文“Tuned LLM: Fine-tuning the LLM with LoRA [10].”及 p.15 Appendix B.1 的 lora_r/lora_alpha 设置，专名准确。修正组（5，字段=canonical_name）：P011_M001 | “G-Retriever 四步流程” → “G-Retriever” | PDF p.6 §5 原文“we introduce G-Retriever, a new architecture tailored for GraphQA, which integrates the strengths of GNNs, LLMs, and RAG.”及“G-Retriever comprises four main steps: indexing, retrieval, subgraph construction and generation”，去除中文流程性赘述，保留别名 G-Retriever；P011_M002 | “把子图检索表述为 PCST(带边奖赏的改造)” → “Prize-Collecting Steiner Tree (PCST)” | PDF p.7 §5.3 原文“Prize-Collecting Steiner Tree (PCST). The PCST problem aims to find a connected subgraph that maximizes the total prize values of its nodes while minimizing the total costs of its edges.”及“The original PCST algorithm is designed for node prizes only. However, given the significance of edge semantics in certain scenarios, we adapt the algorithm to accommodate edge prizes as follows”，把中文叙述句改为原文方法名，别名 PCST 保留；P011_M003 | “图提示微调(graph prompt tuning)” → “Graph Prompt Tuning” | PDF p.8 §5.4 小标题“LLM Generation with Graph Prompt Tuning”，去除中文与重复括注，保留别名 graph prompt tuning；P011_M009 | “PCST 近似线性求解器” → “Near-Linear-Time PCST Solver” | PDF p.7 §5.3 原文“Finally, we optimize the PCST problem using a near-linear time approach [9].”，中文描述改为对应英文术语；P011_M010 | “MiniGPT-4 式基线” → “MiniGPT-4 Baseline” | PDF p.2 §1 原文“we employ a baseline method that adapts MiniGPT-4 [57] to graphs, where a frozen LLM interacts with a trainable GNN that encodes graph data as a soft prompt”及 p.21 Appendix“For our baseline, we adapted MiniGPT-4 [57] to graph contexts.”，去除“式”并改为 Baseline，保留别名 MiniGPT-4。处置=CONFIRMED + FIX：按上述 5 项保留、5 项改名修正 canonical_name，完整覆盖 10 个实体；不拆分工作表记录；M007 双 GNN 命名与 M004 基准名已在备注说明，供后续结构化应用评估。
```

### B.103 review_item:P011_REV002（category_missing）

```
对象=P011_M001（review_item:P011_REV002；canonical_name=“G-Retriever 四步流程”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.6 §5 原文“we introduce G-Retriever, a new architecture tailored for GraphQA, which integrates the strengths of GNNs, LLMs, and RAG.”及“G-Retriever comprises four main steps: indexing, retrieval, subgraph construction and generation, as depicted in Figure 3.”；功能=G-Retriever 整体架构：索引、检索、子图构造、生成四步组成的图问答 RAG 系统框架；处置=method_category由Other改为System_Architecture；理由=PDF明确其为整合 GNN、LLM 与 RAG 的完整新架构及四步端到端流程，与既有整体框架归 System_Architecture 口径一致；非单一检索/语言组件、损失或训练策略。
```

### B.104 review_item:P011_REV003（category_missing）

```
对象=P011_M002（review_item:P011_REV003；canonical_name=“把子图检索表述为 PCST(带边奖赏的改造)”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p7 §5.3 原文“The Prize-Collecting Steiner Tree algorithm [2] serves as our primary method for identifying such optimally sized and relevant subgraphs.”及“we adapt the algorithm to accommodate edge prizes as follows: Consider an edge e with a cost Ce and a prize Pe... replacing edge e with a ‘virtual node’ ve”，p6 §5 原文“we formulate subgraph retrieval as a PCST optimization problem”；功能=把子图检索表述为带边奖赏改造的 Prize-Collecting Steiner Tree（PCST）优化问题以选取相关子图；处置=method_category由Other改为Retrieval_Algorithm；理由=PDF明确其为子图检索步骤的优化方法（把检索表述为 PCST 优化、改造节点/边奖赏与代价并求最优子图），属检索算法类；不是检索编码模型或整体系统框架。
```

### B.105 review_item:P011_REV004（category_missing）

```
对象=P011_M003（review_item:P011_REV004；canonical_name=“图提示微调(graph prompt tuning)”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.6 §5 原文“we freeze the LLM and use a soft prompting approach on the output of the GNN”；p.8 §5.4 原文“The final stage involves generating the answer Y given the graph token, acting as a soft prompt, and the text embedder output ht... While θ is frozen, the graph token receives gradients, enabling the optimization of the parameters of the graph encoder and the projection layer through standard backpropagation.”；p.8 §6.2 原文“Frozen LLM w/ prompt tuning (PT): Keeping the parameters of the LLM frozen and adapting only the prompt”；功能=冻结 LLM、仅训练图 token 软提示及图编码器/投影层的提示微调生成方法；处置=method_category由Other改为Training_Strategy；理由=PDF将其作为冻结 LLM 参数、只优化提示（图 token）及相关编码层参数的微调/训练配置（PT），与“冻结部分组件、训练另一部分”的训练策略口径一致；不是损失函数或独立语言模型。
```

### B.106 review_item:P011_REV006（category_missing）

```
对象=P011_M005（review_item:P011_REV006；canonical_name=“SentenceBert”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.6 §5.1 原文“Utilizing a pre-trained LM, such as SentenceBert [34], we apply the LM to xn, yielding the representation zn”；p.8 §6.1 原文“In the indexing step, we use SentenceBert [34] as the LM to encode all node and edge attributes.”；p.7 §5.2 原文“we use a cosine similarity function, cos(·, ·), to measure the similarity between the query representation and the node/edge embeddings”；功能=将节点/边文本属性与查询编码为稠密向量、用于余弦相似度 kNN 检索的预训练句子嵌入模型；处置=method_category由Other改为Retrieval_Model；理由=对象是节点/边/查询的稠密向量编码器并直接用于余弦相似度检索，属稠密检索/嵌入模型类，与既有 mxbai 等嵌入检索模型归 Retrieval_Model 口径一致。
```

### B.107 review_item:P011_REV007（category_missing）

```
对象=P011_M006（review_item:P011_REV007；canonical_name=“Llama2-7b”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.8 §6.1 原文“In the generation step, we use the open-source Llama2-7b [42] as the LLM and Graph Transformer [37] as the graph encoder.”；p.15 Appendix B.1 原文“We use the open-sourced Llama2-7b [42] as the LLM backbone.”；功能=作为 G-Retriever 生成阶段基座大语言模型的开源 Llama2-7b；处置=method_category由Other改为Language_Model；理由=PDF明确其为预训练大语言模型（LLM backbone），属语言模型类。
```

### B.108 review_item:P011_REV009（category_missing）

```
对象=P011_M008（review_item:P011_REV009；canonical_name=“LoRA”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.8 §6.2 原文“Tuned LLM: Fine-tuning the LLM with LoRA [10].”；p.15 Appendix B.1 原文“In fine-tuning the LLM with LoRA [10], the lora_r parameter (dimension for LoRA update matrices) is set to 8, and lora_alpha (scaling factor) is set to 16. The dropout rate is set to 0.05.”；功能=用 LoRA 低秩适配对 LLM 做参数高效微调的训练微调策略；处置=method_category由Other改为Training_Strategy；理由=PDF明确其为微调 LLM 的方法配置（Tuned LLM 设置与 lora_r/lora_alpha 超参），属训练/微调策略类，与既有微调策略归 Training_Strategy 口径一致。
```

### B.109 review_item:P011_REV011（category_missing）

```
对象=P011_M010（review_item:P011_REV011；canonical_name=“MiniGPT-4 式基线”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.2 §1 原文“we employ a baseline method that adapts MiniGPT-4 [57] to graphs, where a frozen LLM interacts with a trainable GNN that encodes graph data as a soft prompt”；p.21 Appendix 原文“For our baseline, we adapted MiniGPT-4 [57] to graph contexts. This approach involves a frozen LLM interacting with a trainable GNN that encodes graph data as a soft prompt, denoted as LLM+Graph Prompt Tuning.”；功能=把 MiniGPT-4 式冻结 LLM + 可训练 GNN 软提示结构迁移到图任务的基线系统；处置=method_category由Other改为System_Architecture；理由=该基线是冻结 LLM 与可训练 GNN（图数据编码为软提示）组合的完整模型/系统架构，与基线系统归 System_Architecture 口径一致；非单一模型组件、损失或训练策略。
```

### B.110 review_item:P012_REV001（self_named_entities）

```
对象=review_item:P012_REV001（paper_id=P012；Zotero PDF《Wu 等 - STARK Benchmarking LLM Retrieval on Textual and Relational Knowledge Bases.pdf》）；告警=self_named_entities：12 个 Method 实体的 canonical_name 直接取自抽取产物 name，未与参考图谱对齐（本篇无人图谱）；其中 7 个含中文描述，9 个已补英文别名（共 19 条）。PDF p.1（标题/摘要）、p.2 §2、p.4 §2.2、p.5 §2.4、p.5–6 §2.5、p.6 §2.6、p.7 §3.1、p.8 Table 6/7 均已复核（注：PDF 字体排版在文本提取中把 STARK 显示为“STA RK”，为排版字距所致，非拼写错误）。保留组（5）：P012_M007“BM25”见 p.7 §3.1 原文“Sparse Retriever: BM25 [39] is a traditional yet powerful sparse retrieval method based on term frequency-inverse document frequency (TF-IDF).”，专名准确；P012_M008“DPR / ANCE / QAGNN”见 p.7 §3.1 原文“Small Dense Retrievers: DPR [26], ANCE [52], and QAGNN [56].”，三名均见原文且别名已含三者，保留但备注混合三个稠密检索模型、后续可评估拆分；P012_M009“ada-002 / voyage / LLM2Vec / GritLM-7b”见 p.7 §3.1 原文“LLM-based Dense Retrievers: text-embedding-ada-002 (abbrev. ada-002) [36], voyage-large-2-instruct (abbrev. voyage-l2-instruct) [1], LLM2Vec-Meta-Llama-3-8B-Instruct-mntp (abbrev. LLM2Vec) [3], and GritLM-7b [33].”，均用论文缩写且别名含四者，保留但备注混合四模型；P012_M010“multi-ada-002 / ColBERTv2”见 p.7 §3.1 原文“Multivector Retrievers: multi-ada-002 [36] and ColBERTv2 [41].”，两名准确且别名已含，保留但备注混合两模型；P012_M012“PrimeKG / obgn-mag / Amazon Reviews”见 p.4 §2.2 对三个 SKB 的说明“Amazon Semi-structured Knowledge Base... MAG Semi-structured Knowledge Base... Prime Semi-structured Knowledge Base. We leverage the exisiting knowledge graph PrimeKG [8]... We derive its relational structure by extracting a subgraph from obgn-mag [19]...”，为三个半结构化知识库名，保留但备注其更像数据集/资源而非 Method。修正组（7，字段=canonical_name）：P012_M001 | “STARK 基准(三个 SKB + 两套查询)” → “STARK Benchmark” | PDF p.1 标题“STARK: Benchmarking LLM Retrieval on Textual and Relational Knowledge Bases”及 p.1 摘要“we develop STA RK（PDF 排印，即 STARK）, a large-scale Semi-structure retrieval benchmark on Textual and Relational Knowledge Bases”，p.3 原文“STARK provides a comprehensive evaluation of retrieval systems across diverse contexts and domains.”，去除中文括注摘要，改为简称+Benchmark，保留别名 STARK/SKB；P012_M002 | “四步合成流水线” → “Query Synthesis Pipeline” | PDF p.5 §2.4 小标题“2.4 Benchmark Construction: Synthesized Queries”及原文“In Figure 3, we present a novel pipeline that synthesizes the SKB queries and automatically generates the ground truth answers. ... It involves four steps as follows”，p.1 摘要“We design a novel pipeline to synthesize realistic user queries”，把中文流程描述改为原文术语；P012_M003 | “双 LLM 合成(减少单模型偏置)” → “Two-LLM Query Synthesis” | PDF p.5 §2.4 步骤 3) 原文“We use two LLMs to synthesize queries from textual properties and relational requirements, enhancing diversity and reducing bias arise from relying on a single LLM.”，改用相应英文术语；P012_M004 | “多 LLM 交叉校验金标” → “Multi-LLM Answer Filtering” | PDF p.5 §2.4 步骤 4) 原文“Filtering Additional Answers: Finally, we employ multiple LLMs to verify if the candidates from the first step meet the extracted textual properties. Only candidates passing all LLM verifications are included in the final ground truth set.”，改用原文步骤术语；P012_M005 | “查询质量评估(熵 / TTR / 人工)” → “Query Quality Analysis and Human Evaluation” | PDF p.5–6 §2.5 小标题“Synthesized Data Distribution Analysis and Human Evaluation”，p.6 原文“We measure query diversity using Shannon Entropy for word distribution and Type-Token Ratio (TTR) for unique words.”及“Human evaluation. We qualitatively assess sampled queries ... with 63 participants.”，改用英文概括并保留别名 TTR；P012_M006 | “五类检索基线 + 四类指标的统一评测” → “Baseline Retrieval Models and Evaluation Metrics” | PDF p.7 §3.1 小标题“3.1 Baseline Retrieval Models and Evaluation Metrics”，原文“We extensively evaluate five classes of retrieval models described below.”及“The performance of these models are measured using standard retrieval metrics below.”（Hit@k、Recall@k、MRR；表中列为 Hit@1、Hit@5、R@20、MRR 四列），改用小节标题并避免中文计数歧义；P012_M011 | “GPT-4 / Claude3 重排器” → “GPT-4 / Claude3 Rerankers” | PDF p.7 §3.1 原文“LLM Rerankers: Claude3 and GPT-4 rerankers [11, 62]. These models improve the precision of top-k ada-002 results by reranking them using large language models. We employ GPT-4-turbo (gpt-4-1106-preview) and Claude3 (claude-3-opus)”，中文“重排器”改为原文英文 Rerankers，保留别名 GPT-4、Claude3。处置=CONFIRMED + FIX：按上述 5 项保留、7 项改名修正 canonical_name，完整覆盖 12 个实体；不拆分工作表记录；M008/M009/M010 多模型合称、M012 数据集性质见备注，供后续结构化应用评估。
```

### B.111 review_item:P012_REV008（category_missing）

```
对象=P012_M007（review_item:P012_REV008；canonical_name=“BM25”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.7 §3.1 原文“Sparse Retriever: BM25 [39] is a traditional yet powerful sparse retrieval method based on term frequency-inverse document frequency (TF-IDF). It computes relevance scores by considering the frequency of query terms in documents, adjusted for term rarity and document length.”；功能=按词频-逆文档频率（TF-IDF）及文档长度计算相关性分数的稀疏词法检索/排序算法；处置=method_category由Other改为Retrieval_Algorithm；理由=PDF明确其为基于 TF-IDF 的稀疏检索方法（按词项频率等打分排序），属检索算法类，与既有 BM25 归 Retrieval_Algorithm 口径一致；非稠密检索模型或语言模型。
```

### B.112 review_item:P012_REV009（category_missing）

```
对象=P012_M008（review_item:P012_REV009；canonical_name=“DPR / ANCE / QAGNN”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.7 §3.1 原文“Small Dense Retrievers: DPR [26], ANCE [52], and QAGNN [56]. These compact models generate dense embeddings for both queries and documents, computing retrieval scores based on embedding similarities.”；p.8 Table 6/7 行“DPR (roberta)”“ANCE (roberta)”“QAGNN (roberta)”；功能=为查询和文档生成稠密嵌入并按嵌入相似度计算检索分数的三个小型稠密检索模型；处置=method_category由Other改为Retrieval_Model；理由=PDF明确其为三类紧凑稠密检索模型（生成 query/document dense embeddings 并算相似度），属稠密检索模型类，与既有 DPR/ANCE 等归 Retrieval_Model 口径一致；备注=单一实体合称三个模型，本层不拆分，供后续评估。
```

### B.113 review_item:P012_REV010（category_missing）

```
对象=P012_M009（review_item:P012_REV010；canonical_name=“ada-002 / voyage / LLM2Vec / GritLM-7b”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.7 §3.1 原文“LLM-based Dense Retrievers: text-embedding-ada-002 (abbrev. ada-002) [36], voyage-large-2-instruct (abbrev. voyage-l2-instruct) [1], LLM2Vec-Meta-Llama-3-8B-Instruct-mntp (abbrev. LLM2Vec) [3], and GritLM-7b [33]. These models leverage LLMs to generate dense embeddings that are more contextually expressive.”；功能=利用 LLM 生成上下文表达更强的稠密嵌入的四个基于 LLM 的稠密检索模型；处置=method_category由Other改为Retrieval_Model；理由=PDF明确其为基于 LLM 的 dense retrieval models（生成稠密嵌入并用于检索），属检索模型类；备注=单一实体合称四个模型，本层不拆分，供后续评估。
```

### B.114 review_item:P012_REV011（category_missing）

```
对象=P012_M010（review_item:P012_REV011；canonical_name=“multi-ada-002 / ColBERTv2”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.7 §3.1 原文“Multivector Retrievers: multi-ada-002 [36] and ColBERTv2 [41]. Beyond ada-002 which represents a document as an embedding, multi-ada-002 splits each document into overlapping chunks and embeds them using the same encoder as the query. Similarity scores between the query and chunks are aggregated using the average of the top-3 similarities, which we found to perform best. ColBERTv2 represents each document as multiple token-level embeddings for fine-grained matching, capturing richer semantic information.”；功能=多向量检索模型合称：multi-ada-002 分块嵌入并按 top-3 相似度聚合，ColBERTv2 以 token 级多向量细粒度匹配；处置=method_category由Other改为Retrieval_Model；理由=PDF明确二者为 multivector retrieval models（查询-文档多向量表示与相似度打分），属检索模型类，与 ColBERTv2 等归 Retrieval_Model 口径一致；备注=单一实体合称两个模型，本层不拆分，供后续评估。
```

### B.115 review_item:P012_REV012（category_missing）

```
对象=P012_M011（review_item:P012_REV012；canonical_name=“GPT-4 / Claude3 重排器”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.7 §3.1 原文“LLM Rerankers: Claude3 and GPT-4 rerankers [11, 62]. These models improve the precision of top-k ada-002 results by reranking them using large language models. We employ GPT-4-turbo (gpt-4-1106-preview) and Claude3 (claude-3-opus), setting k = 20 for synthesized queries and k = 10 for human-generated queries. Given a query, the LLMs assign a satisfaction score from 0 to 1 to each candidate”；功能=用 GPT-4-turbo 与 Claude3 作为 LLM 重排器对 top-k 检索候选重新打分/重排的检索重排模型；处置=method_category由Other改为Retrieval_Model；理由=PDF明确其角色为 LLM Rerankers（对检索候选重排、输出 satisfaction score），属检索重排模型类，与交叉编码器重排器归 Retrieval_Model 口径一致；不归 Language_Model（对象是重排检索模型而非通用生成语言模型）。
```

### B.116 review_item:P013_REV001（self_named_entities）

```
对象=review_item:P013_REV001（paper_id=P013；Zotero PDF《Saad-Falcon 等 - 2024 - ARES An Automated Evaluation Framework for Retrieval-Augmented Generation Systems.pdf》，印刷页 338–354）；告警=self_named_entities：12 个 Method 实体的 canonical_name 直接取自抽取产物 name，未与参考图谱对齐（本篇无人图谱）；其中 6 个含中文描述，3 个已补英文别名（共 5 条）。PDF p.1（标题/摘要）、p.2–4（§2–§3.3）、p.5–6（§4.1–§4.3）、p.9–11 References 均已复核。保留组（6）：P013_M007“FLAN-T5 XXL”见 p.5 §4.1 原文“For generating our synthetic datasets, we use FLAN-T5 XXL (Chung et al., 2022).”，专名准确；P013_M008“DeBERTa-v3-Large”见 p.5 原文“We selected DeBERTa-v3-Large (He et al., 2021) for our fine-tuned LLM judge.”，专名准确；P013_M009“gpt-3.5-turbo-16k”见 p.5 原文“For our in-context learning baseline, we use OpenAI’s gpt-3.5-turbo-16k, version 10/23, (Brown et al., 2020) in a zero/few-shot setting.”，专名准确；P013_M010“FAISS + text-embedding-ada-002”见 p.5 原文“we use FAISS IndexFlatL2 for indexing (Johnson et al., 2019) and OpenAI’s text-embedding-ada-002 for generating embeddings.”，两专名准确且别名已含二者，保留但备注混合向量索引工具与嵌入模型；P013_M011“RAGAS 0.0.18”见 p.5 原文“We use version 0.0.18 of RAGAS in our experiments (James and Es, 2023).”，专名+版本准确；P013_M012“Kendall's tau”见 p.6 §4.3 原文“we use the Kendall rank correlation coefficient or Kendall’s τ”，专名准确。修正组（6，字段=canonical_name）：P013_M001 | “三阶段流水线” → “ARES” | PDF p.1 标题“ARES: An Automated Evaluation Framework for Retrieval-Augmented Generation Systems”及 p.2 原文“ARES proceeds in three stages”，p.3 亦述“ARES proceeds in three stages (Figure 1)”，该实体即三阶段 ARES 系统本体，改用系统专名并保留中文描述于别名；P013_M002 | “合成数据 + 两种负例策略” → “LLM Generation of Synthetic Dataset” | PDF p.3 §3.1 小节标题“LLM Generation of Synthetic Dataset”，原文“For generating negatives for fine-tuning our LLM judges, we rely on two novel strategies…”及“1. Weak Negative Generation… 2. Strong Negative Generation…”，去除“+”拼接与中文描述，改用原文章节标题；P013_M003 | “合成查询质量过滤” → “Synthetic Query Quality Filtering” | PDF p.3 原文“We then filter out low-quality queries by testing if a given query can retrieve its original passage as the top result using its retriever.”，中文描述改为对应英文术语；P013_M004 | “三个二分裁判模型” → “LLM Judges” | PDF p.2 原文“Second, it defines three separate judge models to perform three classification tasks (context relevance, answer faithfulness, and answer relevance).”及 p.3“we use our synthetic dataset to fine-tune DeBERTa-v3-Large judges… For each metric, a separate LLM with a binary classifier head is fine-tuned to classify positive and negative examples.”、p.5“our fine-tuned LLM judge”，去除中文数量词与“二分”描述，改用原文术语；P013_M005 | “PPI 置信区间 + 中点排序” → “Prediction-Powered Inference (PPI)” | PDF p.2 原文“prediction-powered inference (PPI; Angelopoulos et al. 2023) to improve model-based evaluation accuracy and provide statistical confidence intervals for RAG scoring”及 p.4“we find the midpoint of each confidence interval and use the midpoints to rank the RAG systems”，改用原文方法名并去除“+”拼接；P013_M006 | “模拟 RAG 系统(mock splits)” → “Mock RAG Systems” | PDF p.5 §4.2 原文“we empirically know the positive and negative examples of the mock RAG system… We generate these mock splits of the given datasets… Each split also represents a different mock RAG system.”，去除中文括注，保留 mock splits 于别名。处置=CONFIRMED + FIX：按上述 6 项保留、6 项改名修正 canonical_name，完整覆盖 12 个实体；不拆分工作表记录；M010 混合索引工具与嵌入模型，供后续评估拆分。
```

### B.117 review_item:P013_REV008（category_missing）

```
对象=P013_M001（review_item:P013_REV008；canonical_name=“ARES”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.1 标题“ARES: An Automated Evaluation Framework for Retrieval-Augmented Generation Systems”、p.2 原文“ARES proceeds in three stages. First, it leverages an LM to construct a synthetic dataset of question–answer pairs... Second, it defines three separate judge models... Third, ARES scores the different RAG systems being assessed using prediction-powered inference (PPI...)”、p.3 §3 原文“ARES proceeds in three stages (Figure 1).”；功能=由合成数据生成、LLM 裁判训练、PPI 置信区间评分三阶段组成的自动化 RAG 评测系统框架；处置=method_category由Other改为System_Architecture；理由=PDF 明确定义 ARES 为端到端三阶段评测系统/流水线（生成合成数据→微调裁判→PPI 评分排序），属整体框架与系统架构，与既有 RAG/评测系统框架归 System_Architecture 口径一致；非单一检索、损失或语言模型组件。
```

### B.118 review_item:P013_REV009（category_missing）

```
对象=P013_M002（review_item:P013_REV009；canonical_name=“LLM Generation of Synthetic Dataset”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.3 §3.1 小标题“LLM Generation of Synthetic Dataset”，正文“We generate synthetic queries and answers from...”“For generating negatives for fine-tuning our LLM judges, we rely on two novel strategies, generating the same number of negatives with each strategy: 1. Weak Negative Generation... 2. Strong Negative Generation...”；功能=用 LLM 由语料段落生成合成问答对，并以弱负例（同文档/不相关段落）与强负例（BM25 召回近邻 + FLAN-T5 对比答案）两策略构造裁判微调训练数据的合成数据生成步骤；处置=method_category由Other改为Data_Preprocessing；理由=PDF 明确其位于裁判微调前的训练数据构造阶段，产出带正负标签的合成问答样本，与既有数据构造/监督目标构造归 Data_Preprocessing 口径一致；不归 Training_Strategy（非优化/训练执行策略）或 Language_Model（非模型本身）。
```

### B.119 review_item:P013_REV010（category_missing）

```
对象=P013_M003（review_item:P013_REV010；canonical_name=“Synthetic Query Quality Filtering”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.3 §3.1 原文“We then filter out low-quality queries by testing if a given query can retrieve its original passage as the top result using its retriever.”及 p.5 §4.1“We use simlarity search over in-domain passages to filter our synthetic queries that cannot retrieve the passage from which they were generated.”；功能=用检索器检验合成查询能否把其源段落召回为 top 结果并据此剔除低质量合成查询的数据清洗/过滤步骤；处置=method_category由Other改为Data_Preprocessing；理由=PDF 明确其功能是过滤合成数据中的低质量查询，属数据预处理/清洗阶段，与既有样本构造与过滤类归 Data_Preprocessing 口径一致；不归 Retrieval_Algorithm（对象是数据过滤流程而非检索排序算法本身）。
```

### B.120 review_item:P013_REV014（category_missing）

```
对象=P013_M007（review_item:P013_REV014；canonical_name=“FLAN-T5 XXL”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.5 §4.1 原文“For generating our synthetic datasets, we use FLAN-T5 XXL (Chung et al., 2022).”；p.3 §3.1“which were created using FLAN-T5 XXL.”；p.9 Limitations“FLAN-T5-XXL (11.3B)”；功能=用于生成合成查询/答案及强负例的预训练大语言模型 FLAN-T5 XXL；处置=method_category由Other改为Language_Model；理由=PDF 明确其为用于 prompt 生成的预训练大语言模型，与既有 T5/BART/GPT 等生成或抽取用 LLM 归 Language_Model 口径一致；非检索模型、训练策略或评测方法。
```

### B.121 review_item:P013_REV015（category_missing）

```
对象=P013_M008（review_item:P013_REV015；canonical_name=“DeBERTa-v3-Large”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.5 §4.1 原文“We selected DeBERTa-v3-Large (He et al., 2021) for our fine-tuned LLM judge.”；p.3 §3.2“we use our synthetic dataset to fine-tune DeBERTa-v3-Large judges”；p.9 Limitations“DeBERTa-v3-Large (304M)”；功能=微调后作为 ARES LLM judge 基座的预训练语言模型 DeBERTa-v3-Large；处置=method_category由Other改为Language_Model；理由=PDF 明确其为所用预训练语言模型（LLM judge backbone），属语言模型类，与既有 BERT 等作为编码器/裁判骨干归 Language_Model 口径一致；备注=裁判评测角色见 M004（保留 Other），本实体仅指基座模型。
```

### B.122 review_item:P013_REV016（category_missing）

```
对象=P013_M009（review_item:P013_REV016；canonical_name=“gpt-3.5-turbo-16k”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.5 §4.1 原文“For our in-context learning baseline, we use OpenAI’s gpt-3.5-turbo-16k, version 10/23, (Brown et al., 2020) in a zero/few-shot setting.”；p.6 §4.3“the GPT-3.5 judge is more readily deployable and does not require any additional fine-tuning.”；功能=作为零/少样本上下文学习（in-context learning）评测基线裁判的大语言模型 GPT-3.5-turbo-16k；处置=method_category由Other改为Language_Model；理由=对象为 OpenAI GPT-3.5 系列大语言模型，与既有 GPT-3.5/GPT-4 归 Language_Model 口径一致；非检索模型或评测指标体系。
```

### B.123 review_item:P014_REV001（self_named_entities）

```
对象=review_item:P014_REV001（paper_id=P014；Zotero PDF《Sun 等 - 2018 - Open Domain Question Answering Using Early Fusion of Knowledge Bases and Text.pdf》，印刷页 4231–4242）；告警=self_named_entities：12 个 Method 实体的 canonical_name 直接取自抽取产物 name，未与参考图谱对齐（本篇无人图谱）；其中 8 个含中文描述，6 个已补英文别名（共 7 条）。PDF p.1（标题/摘要）、p.2（§1–§2.2）、p.3（§2.2）、p.4–5（§3.1–§3.5、Figure 2）、p.6–9（§4–§5）均已复核。保留组（3）：P014_M007“Personalized PageRank”见 p.3 原文“Next we run the Personalized PageRank (PPR) method (Haveliwala, 2002) around these seeds to identify other entities which might be an answer”，专名准确；P014_M009“Lucene”见 p.3 原文“then we populate a Lucene index with sentences from these articles, and retrieve the top ranking ones”及脚注“https://lucene.apache.org/”，专名准确；P014_M010“LSTM”见 p.4 §3.1 原文“H_d^(0) = LSTM(w1, w2, ...), where LSTM refers to a long short-term memory unit.”，专名准确。修正组（9，字段=canonical_name）：P014_M001 | “Early Fusion 策略” → “Early Fusion” | PDF p.2 原文“Instead, we focus on an early fusion strategy, where a single model is trained to extract answers from a question subgraph (Fig 1) containing relevant KB facts as well as text sentences. Early fusion allows more flexibility in combining information from multiple sources.”，去除中文“策略”后缀，保留别名 Early Fusion；P014_M002 | “GRAFT-Net(Graphs of Relations Among Facts and Text Networks)” → “GRAFT-Net” | PDF p.2 原文“we propose a novel graph convolution based neural network, called GRAFT-Net (Graphs of Relations Among Facts and Text Networks)”，canonical_name 只保留模型简称，全称保留在别名中；P014_M003 | “两路并行的子图检索” → “Two-Parallel-Pipeline Subgraph Retrieval” | PDF p.2 原文“We retrieve the subgraph Gq using two parallel pipelines – one over the KB K which returns a set of entities, and the other over the corpus D which returns a set of documents.”，中文描述改为对应英文术语；P014_M004 | “异构更新规则” → “Heterogeneous Update Rules” | PDF p.2 原文“First, we propose heterogeneous update rules that handle KB nodes differently from the text nodes”及 p.4 §3.2 小标题“Heterogeneous Updates”，改用原文术语；P014_M005 | “有向传播(个性化 PageRank)” → “Directed Propagation” | PDF p.2 原文“we introduce a directed propagation method, inspired by personalized Pagerank in IR (Haveliwala, 2002)”及 p.5 §3.3 小标题“Directed Propagation.”，去除中文括注（别名 PageRank 保留）；P014_M006 | “Fact Dropout 正则” → “Fact Dropout” | PDF p.5 原文“we randomly drop edges from the graph during training with probability p0. We call this fact-dropout.”，去除中文“正则”后缀（别名 Fact Dropout 保留）；P014_M008 | “DrQA 加权词袋” → “DrQA Weighted Bag-of-Words” | PDF p.3 原文“first we retrieve the top 5 most relevant Wikipedia articles, using the weighted bag-of-words model from DrQA (Chen et al., 2017)”，中文描述改为原文英文术语；P014_M011 | “R-GCN 的关系变换改为关系向量” → “Relation Vectors instead of Matrices” | PDF p.4 原文“Previous work on Relational-Graph Convolution Networks (Schlichtkrull et al., 2017) used a linear projection for ψr... Hence in this work we use relation vectors xr for r ∈ Rq instead of matrices”，将中文叙述改为原文英文术语；P014_M012 | “远程监督” → “Distant Supervision” | PDF p.2 原文“Training data for the second step is generated using distant supervision.”，中文描述改为原文英文术语。处置=CONFIRMED + FIX：按上述 3 项保留、9 项改名修正 canonical_name，完整覆盖 12 个实体；不拆分工作表记录；M003 与其子组件 M005/M007/M008/M009 的实体边界问题已在备注说明，供后续结构化应用评估。
```

### B.124 review_item:P014_REV005（category_missing）

```
对象=P014_M001（review_item:P014_REV005；canonical_name=“Early Fusion”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.2 原文“Instead, we focus on an early fusion strategy, where a single model is trained to extract answers from a question subgraph (Fig 1) containing relevant KB facts as well as text sentences. Early fusion allows more flexibility in combining information from multiple sources.”及 p.2“aggregate their predictions using some heuristic... We call this approach late fusion, and show that it can be sub-optimal...”；功能=把 KB 事实与文本句子在检索/建图早期融合进同一问题子图并由单一模型统一抽取答案的融合策略（相对于 late fusion 的后期集成）；处置=method_category由Other改为Fusion_Method；理由=PDF 明确定义其为 early fusion strategy：在单一模型/同一问题子图中融合 KB 与文本两源信息，并与 late fusion 对比论证其优势，属融合多源检索/证据的方法策略；与既有 Fusion_Method（Hybrid RAG、Uncertainty Ensemble、Fusion-in-Decoder 等融合策略）口径一致。
```

### B.125 review_item:P014_REV006（category_missing）

```
对象=P014_M002（review_item:P014_REV006；canonical_name=“GRAFT-Net”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.1 原文“we propose a novel model, GRAFT-Net, for extracting answers from a question-specific subgraph containing text and KB entities and relations.”、p.2 原文“we propose a novel graph convolution based neural network, called GRAFT-Net (Graphs of Relations Among Facts and Text Networks), specifically designed to operate over heterogeneous graphs of KB facts and text”；功能=在 KB 事实与文本构成的异构图（问题子图）上做图卷积表示与节点分类抽取答案的端到端图神经网络 QA 模型/系统；处置=method_category由Other改为System_Architecture；理由=PDF 明确其为完整端到端图卷积 QA 模型（问题子图构建后由 GRAFT-Net 统一表示并分类答案），属整体模型/系统架构，与既有端到端 QA/RAG 系统归 System_Architecture 口径一致；非单一检索器、损失函数或训练策略。
```

### B.126 review_item:P014_REV007（category_missing）

```
对象=P014_M003（review_item:P014_REV007；canonical_name=“Two-Parallel-Pipeline Subgraph Retrieval”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.2 §2.2 原文“We retrieve the subgraph Gq using two parallel pipelines – one over the KB K which returns a set of entities, and the other over the corpus D which returns a set of documents.”；p.3 原文“we perform text retrieval in two steps: first we retrieve the top 5 most relevant Wikipedia articles... then we populate a Lucene index with sentences from these articles, and retrieve the top ranking ones”；功能=并行运行 KB 路（实体链接、PPR 扩展实体）与文本路（DrQA 加权词袋检索文章 + Lucene 检索句子）来构造问题子图的两路并行的子图检索流程；处置=method_category由Other改为Retrieval_Algorithm；理由=PDF 明确其为构造问题子图的两路并行检索步骤/流程（one over the KB, the other over the corpus），与既有检索步骤（PPR 检索、查询实体链接、得分聚合等）归 Retrieval_Algorithm 口径一致；非独立稠密检索模型（其底层组件已分别单列为 M005/M007/M008/M009）。
```

### B.127 review_item:P014_REV009（category_missing）

```
对象=P014_M005（review_item:P014_REV009；canonical_name=“Directed Propagation”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.2 原文“Second, we introduce a directed propagation method, inspired by personalized Pagerank in IR (Haveliwala, 2002), which constrains the propagation of embeddings in the graph to follow paths starting from seed nodes linked to the question”及 p.5 §3.3 小标题“Directed Propagation.”、“we develop a technique inspired from personalized PageRank in IR (Haveliwala, 2002). The propagation starts at the seed entities Sq mentioned in the question.”；功能=在异构图表示传播中从问题链接的种子实体出发、沿有向路径传播实体表征以支持多跳推理的检索引导传播方法；处置=method_category由Other改为Retrieval_Algorithm；理由=PDF 明确其为受 PPR 启发的有向传播算法，用于子图/图嵌入检索传播并约束从种子到答案的多跳路径；与既有检索步骤（PPR 图检索、种子链接、得分调制等）归 Retrieval_Algorithm 口径一致；通用 Personalized PageRank 算法本身另列为 M007（KEEP Other）。
```

### B.128 review_item:P014_REV010（category_missing）

```
对象=P014_M006（review_item:P014_REV010；canonical_name=“Fact Dropout”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.5 §3.5 小标题“Regularization via Fact Dropout”，原文“To encourage the model to learn a robust classifier, which exploits all available sources of information, we randomly drop edges from the graph during training with probability p0. We call this fact-dropout. It is similar to DropConnect (Wan et al., 2013).”；p.7 原文“We also use fact dropout regularization in the KB+Text setting tuned between {0, 0.2, 0.4}.”；功能=训练时以概率 p0 随机丢弃图中 KB 事实边、迫使模型同时利用文本与 KB 信息的正则化训练技术；处置=method_category由Other改为Training_Strategy；理由=PDF 明确其为训练阶段正则化技术（during training randomly drop edges；Regularization via Fact Dropout），现有枚举无 Regularization 类，与既有训练期策略/归纳偏置类（如预训练排除平凡候选、两阶段微调等）归 Training_Strategy 口径一致；备注=实体原中文名含“正则”，其本质为训练期正则化策略。
```

### B.129 review_item:P014_REV012（category_missing）

```
对象=P014_M008（review_item:P014_REV012；canonical_name=“DrQA Weighted Bag-of-Words”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.3 §2.2 原文“We perform text retrieval in two steps: first we retrieve the top 5 most relevant Wikipedia articles, using the weighted bag-of-words model from DrQA (Chen et al., 2017); then we populate a Lucene index with sentences from these articles, and retrieve the top ranking ones d1, ..., dD, based on the words in the question.”；功能=文本检索第一阶段用 DrQA 的加权词袋稀疏打分从 Wikipedia 召回 top-5 相关文章的加权词项排序/检索方法；处置=method_category由Other改为Retrieval_Algorithm；理由=PDF 描述其为文本检索第一阶段的加权词袋稀疏打分方法（weighted bag-of-words model，按问题词项加权检索文章），属稀疏检索/排序算法，与既有 BM25 等稀疏检索算法归 Retrieval_Algorithm 口径一致；非稠密检索模型或索引工具（第二阶段 Lucene 索引另列 M009）。
```

### B.130 review_item:P014_REV013（category_missing）

```
对象=P014_M009（review_item:P014_REV013；canonical_name=“Lucene”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.3 §2.2 原文“then we populate a Lucene index with sentences from these articles, and retrieve the top ranking ones d1, ..., dD, based on the words in the question.”，脚注 3“https://lucene.apache.org/”；p.6 原文“we further add the top 50 sentences (along with their article titles) to the subgraph using Lucene search over the text corpus.”；功能=对文章句子建立全文索引并检索 top 排名句子的搜索引擎/索引库 Apache Lucene；处置=method_category由Other改为Index_Tool；理由=对象为检索/索引基础设施工具库（Apache Lucene），PDF 明确用于建句子索引与全文检索，与既有 Elasticsearch、FAISS 等归 Index_Tool 口径一致；非检索模型或语言模型。
```

### B.131 review_item:P014_REV016（category_missing）

```
对象=P014_M012（review_item:P014_REV016；canonical_name=“Distant Supervision”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.2 原文“Training data for the second step is generated using distant supervision.”；p.2 原文“we use our proposed model GRAFT-Net to classify each node as being an answer or not. Training data for the second step is generated using distant supervision.”；功能=用 KB 中问题实体到答案实体的连接/既有事实自动生成第二步节点分类训练样本（正负答案标签）的远程监督训练数据构造方法；处置=method_category由Other改为Data_Preprocessing；理由=PDF 明确其用途是生成训练数据（Training data ... generated using distant supervision），属训练数据/监督标签构造环节，与既有监督目标构造/训练样本构造归 Data_Preprocessing 口径一致；备注=属弱监督标注方式，供后续评估是否改归 Training_Strategy。
```

### B.132 review_item:P015_REV001（self_named_entities）

```
对象=review_item:P015_REV001（paper_id=P015；Zotero PDF《Sun 等 - 2019 - PullNet Open Domain Question Answering with Iterative Retrieval on Knowledge Bases and Text.pdf》，印刷页 2380–2390）；告警=self_named_entities：12 个 Method 实体的 canonical_name 直接取自抽取产物 name，未与参考图谱对齐（本篇无人图谱）；其中 9 个含中文描述，9 个已补英文别名（共 12 条）。PDF p.1（标题/摘要）、p.2（§1）、p.3–4（§3.1–§3.2.4、Algorithm 1）、p.5–6（§3.3–§4.4）、p.8（Figure 1a）均已复核。保留组（3）：P015_M008“Lucene + IDF”见 p.4 §3.2.2 原文“We use an IDF-based retrieval system, Lucene (McCandless et al., 2010)… and are ranked by their IDF similarity to the question q.”，两专名准确且别名已含二者，保留但备注混合检索系统与 IDF 排序；P015_M011“PageRank-Nibble”见 p.6 原文“we used the PageRank-Nibble algorithm (Andersen et al., 2006b)”及 p.8 Figure 1a 图注“Recall of graphs retrieved by PageRank-Nibble compared with PullNet.”，专名准确；P015_M012“PyTorch + Adam”见 p.5 §3.3 原文“The learned parts of the model are implemented in PyTorch, using an ADAM optimizer (Kingma and Ba, 2014)”，两专名准确且别名已含二者，保留但备注混合框架与优化器。修正组（9，字段=canonical_name）：P015_M001 | “迭代式子图构造(iterative subgraph construction)” → “Iterative Subgraph Construction” | PDF p.3 §3.2.1 标题“Iterative subgraph construction”及 p.1 摘要“PullNet uses an iterative process to construct a question-specific subgraph that contains information relevant to the question.”，去除中文与括号内英文重复表述，保留英文原名；P015_M002 | “可学习的 pull 分类器” → “Pull Classifier” | PDF p.2 §1 原文“PullNet learns when and where to apply these “pull” operations with another graph CNN classifier. The “pull” classifier is weakly supervised, using question-answer pairs.”及 p.5 §3.3“When we train the classify pullnodes classifier in iteration t”，中文描述改为原文术语；P015_M003 | “四类 Pull 操作” → “Pull Operations” | PDF p.4 §3.2.2 标题“Pull Operations”，原文“The two extraction operations are relatively simple. The pull entities(vd) operation… The pull headtail(vf) operation… The retrieval operations are more complex. The pull docs(ve, q)) operation… pull facts(ve, q)”，去除中文数量词“四类”；P015_M004 | “Update 操作” → “Update Operation” | PDF p.4 §3.2.4 标题“The Update Operation”及原文“The update operation takes the question subgraph G^{t−1}_q from the previous iteration and updates it by adding the newly retrieved entity nodes…”，中文“操作”改为原文术语；P015_M005 | “基于最短路径的弱监督” → “Shortest-Path Weak Supervision” | PDF p.5 §3.3 原文“We use these to find all shortest paths in the KB between the question entities and answer entities. Each entity e that appears in such a shortest path will be marked as a candidate intermediate entities.”及 p.4“We thus need to use weak supervision to train the classifiers described above.”，中文描述改为对应英文术语；P015_M006 | “Teacher forcing 变体” → “Teacher Forcing Variant” | PDF p.5 §3.3 原文“In training we use a variant of teacher forcing.”，统一为英文命名并保留别名 Teacher forcing；P015_M007 | “GRAFT-Net 的图 CNN” → “GRAFT-Net Graph CNN” | PDF p.1 摘要“a graph convolutional network (graph CNN) is used to identify…”及 p.4 §3.2.3“We use the same CNN architecture used by GRAFT-Net (Sun et al., 2018) for classification.”，中文“的图”改英文术语，保留别名 GRAFT-Net、CNN；P015_M009 | “关系—问题相似度 S(r,q)” → “Relation-Question Similarity S(r,q)” | PDF p.4 §3.2.2 原文“they are ranked based on the similarity S(r, q) between the fact’s relation r and the question q… we learn S(r, q)… S(r, q) = sigmoid(h_r^T h_q)”，中文描述改为英文术语；P015_M010 | “实体链接器(Ji 等 2014)” → “Entity Linker (Ji et al., 2014)” | PDF p.3 §3.1 原文“an entity linker (Ji et al., 2014) has been applied to detect and ground entity mentions”及 p.4 §3.2.2“calls an entity linker”，中文改为原文术语，括注“Ji 等”改为原文引用格式（备注：别名表当前仅含“Ji”，后续可补全）。处置=CONFIRMED + FIX：按上述 3 项保留、9 项改名修正 canonical_name，完整覆盖 12 个实体；不拆分工作表记录；M008 混合检索系统与 IDF 排序见备注，供后续评估拆分。
```

### B.133 review_item:P015_REV003（category_missing）

```
对象=P015_M001（review_item:P015_REV003；canonical_name=“Iterative Subgraph Construction”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.3 §3.2.1 标题“Iterative subgraph construction”，p.1 摘要原文“PullNet uses an iterative process to construct a question-specific subgraph that contains information relevant to the question. In each iteration, a graph convolutional network (graph CNN) is used to identify…”及 p.3 原文“The question subgraph is constructed iteratively... PullNet then iteratively expands the subgraph by choosing nodes from which to “pull” information about, from the KB or corpus as appropriate.”；功能=以问题子图为起点、按 T 轮迭代重复“分类待扩展节点→执行 Pull 操作→更新子图”、逐步从 KB 与语料拉取信息构造问题子图的迭代检索/子图构造流程；处置=method_category由Other改为Retrieval_Algorithm；理由=PDF 明确其为迭代检索过程/子图构造流程（iterative process / iterative retrieval process），核心是每轮选择节点并检索扩展，与既有迭代检索方法（如 IRCoT 类多步检索流程）及检索步骤归 Retrieval_Algorithm 口径一致；非整体系统框架（本实体为 PullNet 中的迭代检索过程）或单一模型组件。
```

### B.134 review_item:P015_REV004（category_missing）

```
对象=P015_M002（review_item:P015_REV004；canonical_name=“Pull Classifier”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.2 §1 原文“PullNet relies on a small set of retrieval operations, each of which expands a graph node by retrieving new information from the KB or the corpus. PullNet learns when and where to apply these “pull” operations with another graph CNN classifier. The “pull” classifier is weakly supervised, using question-answer pairs.”；p.5 §3.3“When we train the classify pullnodes classifier in iteration t...”；功能=在每轮迭代中基于图 CNN 节点表示对实体节点打分、决定下一步从哪些节点“pull”信息的弱监督检索决策分类器；处置=method_category由Other改为Retrieval_Algorithm；理由=PDF 明确其功能是学习何时/从何处执行检索操作（learns when and where to apply these pull operations），属迭代检索中的检索决策步骤；与既有检索决策/概率阈值策略归 Retrieval_Algorithm 口径一致；非独立稠密检索编码器或语言模型（其基于的图 CNN 架构另列 M007）。备注=虽为可学习分类器，但其回答检索决策问题，本层归 Retrieval_Algorithm。
```

### B.135 review_item:P015_REV005（category_missing）

```
对象=P015_M003（review_item:P015_REV005；canonical_name=“Pull Operations”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.4 §3.2.2 标题“Pull Operations”，原文“Pull operations either retrieve information from a knowledge source, or extract entities from a fact or document. The two extraction operations are relatively simple. The pull entities(vd) operation inputs a document node vd, calls an entity linker and returns all entities mentioned in vd. The pull headtail(vf) operation inputs a fact node vf and returns the subject and object entity of fact vf. The retrieval operations are more complex. The pull docs(ve, q)) operation retrieves relevant documents from the corpus... The pull facts(ve, q) operation...”；功能=迭代检索中对选中节点执行的四类扩展操作：pull entities（从文档抽取实体）、pull headtail（从事实提取头尾实体）、pull docs（从语料检索文档）、pull facts（从 KB 检索事实）；处置=method_category由Other改为Retrieval_Algorithm；理由=PDF 明确其为检索操作/抽取操作集合（retrieval operations / extraction operations），是迭代检索算法的基本动作，与既有检索步骤归 Retrieval_Algorithm 口径一致；非独立检索模型或索引工具。
```

### B.136 review_item:P015_REV006（category_missing）

```
对象=P015_M004（review_item:P015_REV006；canonical_name=“Update Operation”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.4 §3.2.4 标题“The Update Operation”，原文“The update operation takes the question subgraph G^{t−1}_q from the previous iteration and updates it by adding the newly retrieved entity nodes {ve(f)i} ∪ {ve(d)i}, the text nodes {vdi}, and the fact nodes {vfi}. It also updates the set of edges E based on the definitions of Section 3.1.”；p.3 Algorithm 1 第 10 行“Add new nodes and edges to question graph G^{t+1}_q = update(G^t_q)”；功能=每轮 Pull 操作后把新检索到的实体节点、文本节点、事实节点及相应边合并进上一轮问题子图的图更新步骤；处置=method_category由Other改为Retrieval_Algorithm；理由=其为迭代检索循环 Algorithm 1 内的固定环节（更新子图状态供下一轮检索决策），属迭代检索流程/算法步骤，与既有检索步骤（分数聚合、种子链接等）归 Retrieval_Algorithm 口径一致；备注=非独立模型或系统架构。
```

### B.137 review_item:P015_REV007（category_missing）

```
对象=P015_M005（review_item:P015_REV007；canonical_name=“Shortest-Path Weak Supervision”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.5 §3.3 原文“To train these models, we form an approximation of the ideal question subgraph for question q as follows. Note that in training, the answer entities are available. We use these to find all shortest paths in the KB between the question entities and answer entities. Each entity e that appears in such a shortest path will be marked as a candidate intermediate entities. For each candidate intermediate entity e we record its minimal distance te from the question nodes.”；p.4 §3.3 原文“We thus need to use weak supervision to train the classifiers described above.”；功能=利用 QA 训练数据中已知答案实体，在 KB 中寻找问题实体到答案实体的所有最短路径，并按节点到问题的距离 te 生成弱监督正/负例标签的训练数据构造方法；处置=method_category由Other改为Data_Preprocessing；理由=PDF 明确其产出是供训练 pull 分类器与相似度函数的弱监督样本/标签（按最短路径距离 te 标记候选中间实体并构造正例），属训练监督数据/标签构造环节，与既有监督目标构造/训练样本构造归 Data_Preprocessing 口径一致；备注=属弱监督标注方式，供后续评估是否改归 Training_Strategy。
```

### B.138 review_item:P015_REV008（category_missing）

```
对象=P015_M006（review_item:P015_REV008；canonical_name=“Teacher Forcing Variant”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.5 §3.3 原文“In training we use a variant of teacher forcing. We pull from all entity nodes with a predicted score larger than some threshold θ, rather than only the top k nodes. If, during training, a candidate intermediate entity is not retrieved in iteration te, we add it to the graph anyway.”；功能=训练时把预测分数超过阈值 θ 的全部实体节点（而非仅 top-k）都执行 pull，且漏召回的金标路径中间实体强制补入子图的 teacher forcing 变体训练策略；处置=method_category由Other改为Training_Strategy；理由=PDF 明确其为训练阶段策略（In training we use a variant of teacher forcing），用于缓解训练/测试检索行为差异，与既有训练策略类（两阶段微调、训练期归纳偏置等）归 Training_Strategy 口径一致；非数据预处理或模型架构。
```

### B.139 review_item:P015_REV011（category_missing）

```
对象=P015_M009（review_item:P015_REV011；canonical_name=“Relation-Question Similarity S(r,q)”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.4 §3.2.2 原文“the retrieved facts are constrained to have ve as their subject or object, and are ranked based on the similarity S(r, q) between the fact’s relation r and the question q. Since it is not obvious how to assess relevance of a fact to a question q, we learn S(r, q) as follows... S(r, q) = sigmoid(h_r^T h_q)... we will train this similarity function as a classifier which predicts which retrieved facts are relevant to the question q.”；功能=用关系嵌入 h_r 与问题 LSTM 表示 h_q 的点积+sigmoid 学习事实关系与问题相关度 S(r,q)、并据此对检索到的事实排序的打分函数/分类器；处置=method_category由Other改为Retrieval_Algorithm；理由=PDF 明确其在事实检索步骤中用于排序/筛选相关事实（ranked based on the similarity S(r, q)），属迭代检索内部的事实检索打分算法/步骤，与既有检索打分/概率聚合步骤归 Retrieval_Algorithm 口径一致；备注=虽以分类器方式训练，其检索功能是关系-问题相关性打分与事实排序，非独立稠密检索模型。
```

### B.140 review_item:P015_REV012（category_missing）

```
对象=P015_M010（review_item:P015_REV012；canonical_name=“Entity Linker (Ji et al., 2014)”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.3 §3.1 原文“In this paper, a document is always a single sentence, to which an entity linker (Ji et al., 2014) has been applied to detect and ground entity mentions.”；p.4 §3.2.2 原文“The pull entities(vd) operation inputs a document node vd, calls an entity linker and returns all entities mentioned in vd.”；功能=在拉取文档节点时检测并链接实体提及（detect and ground entity mentions）的实体链接器（Ji et al., 2014 的 TAC-KBP 实体发现与链接系统）；处置=method_category由Other改为Retrieval_Algorithm；理由=该实体在 PullNet 中作为 pull entities 操作调用的实体链接组件，把文档中的实体提及链接到 KB 实体以支持检索扩展与建图；与既有“在线检索时抽取查询命名实体并链接为种子节点”归 Retrieval_Algorithm 的检索前处理/检索步骤口径一致（属检索流程中的实体链接步骤，非独立检索模型或语言模型）；备注=别名表当前仅含“Ji”，后续可补充完整名称/引用。
```

### B.141 review_item:P015_REV014（category_missing）

```
对象=P015_M012（review_item:P015_REV014；canonical_name=“PyTorch + Adam”）；R10触发时method_category=null，当前已自动填Other（metadata details.before=null, details.after=Other, auto_fixed=true）；PDF p.5 §3.3 原文“The learned parts of the model are implemented in PyTorch, using an ADAM optimizer (Kingma and Ba, 2014), and the full retrieval process of Alg 1 is performed on each minibatch.”；功能=用 PyTorch 实现模型并以 ADAM 优化器学习模型参数（每 minibatch 执行完整 Alg 1 检索过程）的训练实现配置/优化器策略；处置=method_category由Other改为Training_Strategy；理由=对象混合深度学习实现框架（PyTorch，软件工具）与优化器（Adam，训练策略）；按既有口径 Adam 优化器与训练框架配置（如 Fairseq+混合精度、Adam+学习率）归 Training_Strategy（P002_REV016、P009_REV013 先例），取可作方法命名的训练策略部分归入 Training_Strategy；备注=PyTorch 属软件实现框架，建议后续可评估拆分/更名，本层不拆分，不把框架本身误称为模型。
```

### B.142 review_item:P016_REV016（category_missing）

```
对象=review_item:P016_REV016，category_missing，实体P016_M008“MVP”，before=null、after=Other。PDF物理页4 §4.2在KG-to-Text格式处写“we use MVP (Tang et al. 2023), the SOTA KG-to-Text method”。物理页9参考文献题名“MVP: Multi-task Supervised Pre-training for Natural Language Generation.”。论文把它用作把KG转成自然语言句子的预训练生成模型，身份是语言模型，而不是格式名称本身。合法枚举Language_Model比Other更具体。建议修正：实体P016_M008，字段method_category，Other→Language_Model。结论CONFIRMED，final_action=FIX。FIX只记录建议，不改shadow。
```

### B.143 review_item:P016_REV020（category_missing）

```
对象=review_item:P016_REV020，category_missing，实体P016_M012“LoRA”，before=null、after=Other。PDF物理页4 §4.3“fine-tuning by LoRa (Hu et al. 2022)”作为enhancement trick；p.2也写相关方法“use LoRa or other methods to fine-tune the LLM”。物理页8参考文献题名为“LoRA: Low-Rank”。本文中的功能是微调策略。合法枚举Training_Strategy比Other更具体。建议修正：实体P016_M012，字段method_category，Other→Training_Strategy。结论CONFIRMED，final_action=FIX。不改shadow。
```

### B.144 review_item:P017_REV054（category_missing）

```
对象=review_item:P017_REV054，category_missing，实体P017_M008“HippoRAG(Personalized PageRank 扩散检索)”，before=null、after=Other。PDF物理页12 §5.1.3写HippoRAG [71]是diffusion-driven retrieval：查询实体对齐到图节点后作为Personalized PageRank种子，再按特异性重加权选出邻域和段落。这是具体的图检索算法。合法枚举Retrieval_Algorithm比Other更具体。建议修正：实体P017_M008，字段method_category，Other→Retrieval_Algorithm。结论CONFIRMED，final_action=FIX。
```

### B.145 review_item:P017_REV055（category_missing）

```
对象=review_item:P017_REV055，category_missing，实体P017_M009“G-Retriever(Prize-Collecting Steiner Tree 子图检索)”，before=null、after=Other。PDF物理页20写G-Retriever [77]用于KGQA，并把子图检索表述为Prize-Collecting Steiner Tree optimization，以取出与问题相关的证据子图。这是子图检索算法。合法枚举Retrieval_Algorithm比Other更具体。建议修正：实体P017_M009，字段method_category，Other→Retrieval_Algorithm。结论CONFIRMED，final_action=FIX。
```

### B.146 review_item:P017_REV056（category_missing）

```
对象=review_item:P017_REV056，category_missing，实体P017_M010“GraphRAG(社区检测 + 社区摘要)”，before=null、after=Other。PDF物理页21写GraphRAG [50]把传统RAG与graph-based summarization结合：构建LLM导出的知识图，用Leiden等社区检测分组，预先摘要社区，再以map-reduce合成全局答案。这是一套端到端系统流程，不是单一检索算法。合法枚举System_Architecture比Other更具体。建议修正：实体P017_M010，字段method_category，Other→System_Architecture。结论CONFIRMED，final_action=FIX。
```

### B.147 review_item:P017_REV060（category_missing）

```
对象=review_item:P017_REV060，category_missing，实体P017_M014“QA-GNN(working graph 联合推理)”，before=null、after=Other。PDF物理页18写QA-GNN [220]把LM与KG用于问答：编码QA上下文，检索相关子图，构造joint working graph，再用attention-based GNN做消息传递并汇总预测。这是端到端问答模型架构，不是单独的检索算法。合法枚举System_Architecture比Other更具体。建议修正：实体P017_M014，字段method_category，Other→System_Architecture。结论CONFIRMED，final_action=FIX。
```

### B.148 review_item:P018_REV001（self_named_entities）

```
对象=review_item:P018_REV001（P018，self_named_entities，11个Method）。逐名核对原始PDF。M001“CRAG 基准本体(4,409 条问答对 × 5 领域 × 8 类问题)”：p.2“CRAG contains a rich set of 4,409 QA pairs from five domains”，并写simple-fact questions加seven types of complex questions，合计8类；名称概括基准本身，保留。M002“可复现的检索环境:mock API + 网页快照 + mock KG”：p.2提供mock APIs、Brave Search API页面和mock KGs；p.6写mock KGs、snapshots，以及“220K webpages, a KG of 2.6M entities, and 38 mock APIs”。名称对应检索环境，保留。M003“三任务分层评测”：p.4 Task 1 Retrieval Summarization、Task 2 KG and Web Retrieval Augmentation、Task 3 End-to-end RAG，保留。M004“四档打分体系(1 / 0.5 / 0 / -1)”：p.7“score 1, 0.5, 0, and -1 for each perfect, acceptable, missing, and incorrect answer”，保留。M005“两步式自动评测 + 双评审模型”：p.7“two-step method for automatic evaluation”，并用ChatGPT与Llama 3两个评审模型，保留。M006“流量加权评测口径”：p.9“applied traffic weights to the questions”，权重反映各问题类型在真实QA流量中的频率，保留。M007“Brave Search API”：p.2“Brave Search API [5]”，专名准确，保留。M008“Llama 3 70B Instruct(判证据充分性 / 抽查询实体)”不准确：p.5写把问题、标准答案和页面交给“Llama 3 70B Instruct and ask it to judge if the context is sufficient”；但p.7写“we extracted the relevant query entities using llama-3-8B-instruct”。把查询实体抽取也归到70B，混淆了两个模型规模。M009“ChatGPT 与 Llama 3 作自动评审”：p.7两个LLM evaluators，保留。M010“Llama 2 / Llama 3 / Mixtral / Falcon / FLAN-T5 / GPT-4 Turbo(被测系统)”：p.7列出这些被测LLM，保留。M011“Copilot Pro / Gemini Advanced / ChatGPT Plus / Meta SG / Perplexity.ai(工业界 SOTA 被测对象)”：p.9 Table 6列出这五个系统，保留。修正项：P018_M008 | 当前名称“Llama 3 70B Instruct(判证据充分性 / 抽查询实体)” | 建议名称“Llama 3 70B Instruct(判证据充分性) / llama-3-8B-instruct(抽查询实体)” | 理由是充分性判断用70B，查询实体抽取用8B。其余10个名称与PDF对象一致，予以保留。结论CONFIRMED，final_action=FIX。
```

### B.149 review_item:P018_REV013（category_missing）

```
对象=review_item:P018_REV013，category_missing，实体P018_M008“Llama 3 70B Instruct(判证据充分性 / 抽查询实体)”，before=null、after=Other。PDF物理页5用Llama 3 70B Instruct判断上下文是否足以回答问题；p.7用llama-3-8B-instruct抽取查询实体。两者都是指令微调语言模型，尽管名称把规模写混了，实体所指仍是这些Llama模型。合法枚举Language_Model比Other更具体。建议修正：实体P018_M008，字段method_category，Other→Language_Model。名称中的70B与8B混淆属于命名问题，在review_item:P018_REV001处理，本条只改类别。结论CONFIRMED，final_action=FIX。
```

### B.150 review_item:P018_REV014（category_missing）

```
对象=review_item:P018_REV014，category_missing，实体P018_M009“ChatGPT 与 Llama 3 作自动评审”，before=null、after=Other。PDF物理页7“we use two LLM evaluators: ChatGPT (gpt-3.5-turbo-0125) [24] and Llama 3 (llama-3-70B-instruct) [2]”。该实体指用作自动评审的两个语言模型。合法枚举Language_Model比Other更具体。建议修正：实体P018_M009，字段method_category，Other→Language_Model。结论CONFIRMED，final_action=FIX。
```

### B.151 review_item:P018_REV015（category_missing）

```
对象=review_item:P018_REV015，category_missing，实体P018_M010“Llama 2 / Llama 3 / Mixtral / Falcon / FLAN-T5 / GPT-4 Turbo(被测系统)”，before=null、after=Other。PDF物理页7列出被评测模型：Llama 2、Llama 3 Instruct、Mixtral、Falcon、FLAN-T5和GPT-4 Turbo，并给出具体型号。这些是被测大语言模型。合法枚举Language_Model比Other更具体。建议修正：实体P018_M010，字段method_category，Other→Language_Model。结论CONFIRMED，final_action=FIX。
```

### B.152 review_item:P019_REV014（category_missing）

```
对象=review_item:P019_REV014，category_missing，实体P019_M001“QA-GNN 端到端 LM+KG 问答模型”，before=null、after=Other。PDF物理页9结论“We presented QA-GNN, an end-to-end question answering model that leverages LMs and KGs.”；p.2给出由QA上下文节点、相关性打分和注意力GNN组成的整体方法。该实体是论文提出的端到端问答系统模型。合法枚举System_Architecture比Other更具体。建议修正：实体P019_M001，字段method_category，Other→System_Architecture。结论CONFIRMED，final_action=FIX。
```

### B.153 review_item:P019_REV021（category_missing）

```
对象=review_item:P019_REV021，category_missing，实体P019_M008“RoBERTa 等掩码语言模型作为编码器”，before=null、after=Other。PDF物理页2写“we specifically use masked language models (e.g., RoBERTa) as fenc”。该实体是作为编码器的掩码语言模型。合法枚举Language_Model比Other更具体。建议修正：实体P019_M008，字段method_category，Other→Language_Model。结论CONFIRMED，final_action=FIX。
```

### B.154 review_item:P019_REV025（category_missing）

```
对象=review_item:P019_REV025，category_missing，实体P019_M012“图注意力网络(GAT)框架”，before=null、after=Other。PDF物理页4写“our GNN module builds on the graph attention framework (GAT) (Veličković et al., 2018)”，通过迭代消息传递得到节点表示。该实体是图注意力网络框架，属于模型架构。合法枚举System_Architecture比Other更具体。建议修正：实体P019_M012，字段method_category，Other→System_Architecture。结论CONFIRMED，final_action=FIX。
```

## 附录 C. 210条REJECTED理由

### C.1 relation:P017_R026（candidate）

```
PDF核验：P017｜Zhu 等 - 2026 - Graph-based Approaches and Functionalities in Retrieval-Augmented Generation A Comprehensive Survey.pdf｜首页标题 Graph-based Approaches and Functionalities in Retrieval-Augmented Generation: A Comprehensive Survey 已核对（arXiv:2504.10499v2 [cs.IR] 21 Jan 2026；PDF 文件名年份 2026 与首页版本日期一致）
正文：PDF p.23 / 印刷 p.23，§7.4 Evaluation of Tasks，block_id=P017:B0142；"For KGQA, WebQ [15] and WebQSP [222] focus on entity linking and compositional queries over knowledge graphs"（evidence="$[15]$"，正文引用标记 [15]）
参考文献：PDF p.28 / 印刷 p.28；"[15] Berant, J., Chou, A., Frostig, R., and Liang, P. Semantic parsing on freebase from question-answer pairs. In EMNLP (2013), ACL"；同页 "[16] Besta, M., ... Graph of thoughts: Solving elaborate problems with large language models. In AAAI (2024)"
目标：canonical_name=[16] BESTA, M., BLACH, N., KUBICEK, A., GERSTENBERGER, R., PODSTAWSKI, M., GIANINAZZI, L., GAJDA, J., LEHMANN, T., NIEWIADOWSKI, H., NYCZYK, P., AND HOEFLER, T；aliases=["$[15]$"]；resolved_target=null
结论：REJECTED，正文引用标记 [15] 明确指向参考文献 [15] Berant 等（Semantic parsing on freebase from question-answer pairs），但 target_entity canonical_name 为 [16] BESTA...（[16] Besta 等 Graph of thoughts），reference_entry 同时混入 [15]/[16] 两条；引用标记与 target 所指工作不一致，引用关系不成立，resolved_target=null。
```

### C.2 relation:P017_R034（candidate）

```
PDF核验：P017｜Zhu 等 - 2026 - Graph-based Approaches and Functionalities in Retrieval-Augmented Generation A Comprehensive Survey.pdf｜首页标题 Graph-based Approaches and Functionalities in Retrieval-Augmented Generation: A Comprehensive Survey 已核对（arXiv:2504.10499v2 [cs.IR] 21 Jan 2026；PDF 文件名年份 2026 与首页版本日期一致）
正文：PDF p.26 / 印刷 p.26，§10 Future Research Opportunities，block_id=P017:B0156；"they struggle to handle larger or more complex graph structures--especially when a sequence involves a large number of nodes [27, 69]"（evidence="$[27, 69]$"）
参考文献：PDF p.28 / 印刷 p.28；"[27] Chen, N., Li, Y., Tang, J., and Li, J. Graphwiz: An instruction-following language model for graph problems. arXiv preprint arXiv:2402.16029 (2024)."；PDF p.28 "[28] Chen, R., Zhao, T., Jaiswal, A., Shah, N., and Wang, Z. Llaga: Large language and graph assistant, 2024."；PDF p.30 / 印刷 p.30 "[69] Guo, J., Du, L., Liu, H., Zhou, M., He, X., and Han, S. Gpt4graph: Can large language models understand graph structured data ? an empirical evaluation and benchmarking, 2023."
目标：canonical_name=[28] CHEN, R., ZHAO, T., JAISWAL, A., SHAH, N., AND WANG, Z；aliases=["$[27, 69]$"]；resolved_target=null
结论：REJECTED，正文 [27, 69] 分别对应参考文献 [27] Chen, N. 等 GraphWiz 与 [69] Guo, J. 等 GPT4Graph，均非 target_entity 的 [28] Chen, R. 等 LLaGA；alias "$[27, 69]$" 与 target [28] 不匹配，证据未指向 target 所指工作，引用关系不成立，resolved_target=null。
```

### C.3 review_item:P002_REV002（author_year_no_ref）

```
对象=review_item:P002_REV002（paper_id=P002；Zotero PDF《Lewis 等 - 2021 - Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks.pdf》）；告警=正文引用 december 2018 在参考文献中找不到对应条目；PDF p.4，§3 Experiments，原文“Following Lee et al. [31] and Karpukhin et al. [26], we use the December 2018 dump.”；p.7 §4.5 又见“the newer index from our main results (December 2018)”。核查正文 p.1–10、References p.10–16 及附录 p.17–19：两处“December 2018”均指所用 Wikipedia dump 的日期，并与数字引用 [31]、[26] 并列出现，不是作者-年份形式的文献引用；References 中自然不存在名为 december 的条目。处置=REJECTED + final_action=null：告警系把日期误识别为作者-年份引用，所告“找不到对应参考文献”不成立。
```

### C.4 review_item:P002_REV003（numeric_no_ref）

```
对象=review_item:P002_REV003（paper_id=P002）；告警=正文数字引用 $[5, 7, 31, 26]$ 指向 [7]，但参考文献中没有该编号的条目；元数据 number=7、surface=$[5, 7, 31, 26]$；PDF p.4，§3.1 Open-domain Question Answering，原文“We compare RAG to the popular extractive QA paradigm [5, 7, 31, 26], where answers are extracted spans from retrieved documents...”（版面为行内数字引用，并非数学公式；工作表的 $...$ 是抽取时对行内标记的解析包裹）。核对 References：p.10 [5] Danqi Chen 等“Reading Wikipedia to Answer Open-Domain Questions...”；p.11 [7] Christopher Clark and Matt Gardner“Simple and Effective Multi-Paragraph Reading Comprehension...”；p.12 [26] Vladimir Karpukhin 等“Dense passage retrieval for open-domain question answering...”；p.12 [31] Kenton Lee 等“Latent retrieval for weakly supervised open domain question answering...”。处置=REJECTED + final_action=null：[7] 及同组其余三号条目均实际存在于 References，告警“没有该编号条目”与 PDF 不符，属行内引用/表面格式误报。
```

### C.5 review_item:P002_REV004（numeric_no_ref）

```
对象=review_item:P002_REV004（paper_id=P002）；告警=正文数字引用 $[25]$ 指向 [25]，但参考文献中没有该编号的条目；元数据 number=25、surface=$[25]$；PDF p.2，§1 Introduction，原文“...memory networks [64, 55], stack-augmented networks [25] and memory layers [30].”，版面为行内数字引用 [25]（工作表 $[25]$ 的 $ 为抽取包裹，不是数学公式）；References p.12 明确有“[25] Armand Joulin and Tomas Mikolov. Inferring algorithmic patterns with stack-augmented recurrent nets. In Proceedings of the 28th International Conference on Neural Information Processing Systems - Volume 1, NIPS’15...”。处置=REJECTED + final_action=null：[25] 确有对应参考文献条目，告警不成立。
```

### C.6 review_item:P003_REV002（ref_entry_uncited）

```
对象=review_item:P003_REV002（paper_id=P003）；告警=References 第7条（Blondel 2008）“Fast unfolding of communities in large networks”在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.13，条目“Blondel, V. D., Guillaume, J.-L., Lambiotte, R., and Lefebvre, E. (2008). Fast unfolding of communities in large networks. Journal of statistical mechanics: theory and experiment, 2008(10):P10008.”（shadow P003_CITED007 同题）。核查正文 p.1–10、图注（p.4 Figure 1等）、附录 p.18–26、脚注及 References p.13–17：正文 p.3 §2.2 Using Knowledge Graphs with LLMs and RAG 原文“the ability to partition graphs into nested modular communities of closely related nodes (e.g., Louvain, Blondel et al. 2008; Leiden, Traag et al. 2019).”复看结果：正文确以作者-年份“Blondel et al. 2008”引用该文献（与 Louvain 算法名并列）；告警“未找到对应引用标记”不成立。处置=REJECTED + final_action=null。
```

### C.7 review_item:P003_REV003（ref_entry_uncited）

```
对象=review_item:P003_REV003（paper_id=P003）；告警=References 第9条（Cheng 2024）“Lift yourself up: Retrieval-augmented text generation with self-memory”在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.13，条目“Cheng, X., Luo, D., Chen, X., Liu, L., Zhao, D., and Yan, R. (2024). Lift yourself up: Retrieval-augmented text generation with self-memory. Advances in Neural Information Processing Systems, 36.”（shadow P003_CITED009 同题）。核查正文 p.1–10 及各图注、附录 p.18–26、脚注、References：正文 p.3 §2.1 RAG Approaches and Systems 末段原文“GraphRAG leverages summaries over large sections of the data source as a form of ‘self-memory’ (described in Cheng et al. 2024), which are later used to answer queries as in Mao et al. 2020).”复看结果：正文以“Cheng et al. 2024”引用该文献，且语境正是其 self-memory 概念；告警不成立。处置=REJECTED + final_action=null。
```

### C.8 review_item:P003_REV004（ref_entry_uncited）

```
对象=review_item:P003_REV004（paper_id=P003）；告警=References 第14条（Es 2023）“RAGAS: Automated evaluation of retrieval augmented generation”在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.13，条目“Es, S., James, J., Espinosa-Anke, L., and Schockaert, S. (2023). Ragas: Automated evaluation of retrieval augmented generation. arXiv preprint arXiv:2309.15217.”（shadow P003_CITED014 同题）。核查正文 p.1–10、表格与图注、附录 p.18–26、脚注、References：正文 p.4 §2.4 RAG evaluation criteria 原文“Some of these criteria are generic to vector RAG systems and not relevant to global sensemaking, such as ‘context relevance’, ‘faithfulness’, and ‘answer relevance’ (RAGAS, Es et al. 2023).”复看结果：正文在评述 RAG 评测指标时以“RAGAS, Es et al. 2023”引用该条，实际引用标记存在；告警“未找到对应引用标记”不成立。处置=REJECTED + final_action=null。
```

### C.9 review_item:P003_REV005（ref_entry_uncited）

```
对象=review_item:P003_REV005（paper_id=P003）；告警=References 第17条（Fortunato 2010）“Community detection in graphs”在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.13，条目“Fortunato, S. (2010). Community detection in graphs. Physics reports, 486(3-5):75–174.”（shadow P003_CITED017 同题）。核查正文 p.1–10、图注、附录 p.18–26、脚注、References：正文 p.5 §3.1.4 Knowledge Graph → Graph Communities 原文“a variety of community detection algorithms may be used to partition the graph into communities of strongly connected nodes (e.g., see the surveys by Fortunato (2010) and Jin et al. (2021)).”复看结果：正文以叙述式作者-年份“Fortunato (2010)”引用该综述，引用标记存在；告警不成立。处置=REJECTED + final_action=null。
```

### C.10 review_item:P003_REV006（ref_entry_uncited）

```
对象=review_item:P003_REV006（paper_id=P003）；告警=References 第22条（Jin 2021）“A survey of community detection approaches: From statistical modeling to deep learning”在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.14，条目“Jin, D., Yu, Z., Jiao, P., Pan, S., He, D., Wu, J., Philip, S. Y., and Zhang, W. (2021). A survey of community detection approaches: From statistical modeling to deep learning. IEEE Transactions on Knowledge and Data Engineering, 35(2):1149–1170.”（shadow P003_CITED022 同题）。核查正文 p.1–10、图注、附录 p.18–26、脚注、References：正文 p.5 §3.1.4 原文“a variety of community detection algorithms may be used to partition the graph into communities of strongly connected nodes (e.g., see the surveys by Fortunato (2010) and Jin et al. (2021)).”复看结果：正文与 Fortunato (2010) 并列以“Jin et al. (2021)”引用该综述；告警不成立。处置=REJECTED + final_action=null。
```

### C.11 review_item:P003_REV007（ref_entry_uncited）

```
对象=review_item:P003_REV007（paper_id=P003）；告警=References 第26条（Kim 2023）“Tree of clarifications: Answering ambiguous questions with retrieval-augmented large language models”在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.14，条目“Kim, G., Kim, S., Jeon, B., Park, J., and Kang, J. (2023). Tree of clarifications: Answering ambiguous questions with retrieval-augmented large language models. arXiv preprint arXiv:2310.14696.”（shadow P003_CITED026 同题）；p.14 另有 Kim, D. 等 2016，年份不同。核查正文 p.1–10、图注、附录 p.18–26、脚注、References：正文 p.3 §2.1 RAG Approaches and Systems 原文“In particular, GraphRAG is similar to other approaches that use hierarchical indexing to create summaries (similar to Kim et al. 2023; Sarthi et al. 2024).”复看结果：正文以“Kim et al. 2023”引用该 2023 年 Kim 条目（非 2016 年 Kim et al.），引用标记存在；告警不成立。处置=REJECTED + final_action=null。
```

### C.12 review_item:P003_REV008（ref_entry_uncited）

```
对象=review_item:P003_REV008（paper_id=P003）；告警=References 第37条（Mao 2020）“Generation-augmented retrieval for open-domain question answering”在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.14，条目“Mao, Y., He, P., Liu, X., Shen, Y., Gao, J., Han, J., and Chen, W. (2020). Generation-augmented retrieval for open-domain question answering. arXiv preprint arXiv:2009.08553.”（shadow P003_CITED037 同题）。核查正文 p.1–10、图注、附录 p.18–26、脚注、References：正文 p.3 §2.1 原文“GraphRAG leverages summaries over large sections of the data source as a form of ‘self-memory’ (described in Cheng et al. 2024), which are later used to answer queries as in Mao et al. 2020).”复看结果：正文明确以“Mao et al. 2020”引用该文献（原文括号多一右括号为排版笔误，不影响作者年份匹配）；告警不成立。处置=REJECTED + final_action=null。
```

### C.13 review_item:P003_REV009（author_year_no_ref）

```
对象=review_item:P003_REV009（paper_id=P003）；告警=正文引用 microsoft 2023 在参考文献中找不到对应条目；metadata surname=microsoft, year=2023；References 定位：PDF p.15，条目“Microsoft (2023). The impact of large language models on scientific discovery: a preliminary study using gpt-4.”；正文 p.2 §1 Introduction 原文“LLMs such as GPT (Achiam et al., 2023; Brown et al., 2020), Llama (Touvron et al., 2023), and Gemini (Anil et al., 2023) excel at sensemaking in complex domains like scientific discovery (Microsoft, 2023) and intelligence analysis (Ranade and Joshi, 2023).”核查正文 p.1–10、图注、附录 p.18–26 及 References p.13–17：机构作者“Microsoft, 2023”在正文出现且与 p.15 机构条目一一对应，并非缺失。处置=REJECTED + final_action=null：告警“参考文献中找不到对应条目”不成立。
```

### C.14 review_item:P003_REV010（author_year_no_ref）

```
对象=review_item:P003_REV010（paper_id=P003）；告警=正文引用 langchain 2024 在参考文献中找不到对应条目；metadata surname=langchain, year=2024；References 定位：PDF p.14，条目“LangChain (2024). Langchain graphs. https://langchain-graphrag.readthedocs.io/en/latest/.”；正文 p.2 §1 Introduction 原文“versions of the GraphRAG approach are also available as extensions to multiple open-source libraries, including LangChain (LangChain, 2024), LlamaIndex (LlamaIndex, 2024), NebulaGraph (NebulaGraph, 2024), and Neo4J (Neo4J, 2024).”复看结果：正文以工具/机构作者形式“LangChain (LangChain, 2024)”引用，p.14 References 存在同名 2024 条目，作者与年份匹配（非缺失文献）。处置=REJECTED + final_action=null。
```

### C.15 review_item:P003_REV011（author_year_no_ref）

```
对象=review_item:P003_REV011（paper_id=P003）；告警=正文引用 llamaindex 2024 在参考文献中找不到对应条目；metadata surname=llamaindex, year=2024；References 定位：PDF p.14，条目“LlamaIndex (2024). GraphRAG Implementation with LlamaIndex - V2. https://github.com/run-llama/llama_index/blob/main/docs/docs/examples/cookbooks/GraphRAG_v2.ipynb.”（PDF 文本中 URL 因换行/连字略有空格）；正文 p.2 §1 Introduction 原文与 LangChain 并列：“...including LangChain (LangChain, 2024), LlamaIndex (LlamaIndex, 2024), NebulaGraph (NebulaGraph, 2024), and Neo4J (Neo4J, 2024).”复看结果：正文引用工具/机构作者“LlamaIndex, 2024”，References p.14 存在对应条目；告警不成立。处置=REJECTED + final_action=null。
```

### C.16 review_item:P003_REV012（author_year_no_ref）

```
对象=review_item:P003_REV012（paper_id=P003）；告警=正文引用 nebulagraph 2024 在参考文献中找不到对应条目；metadata surname=nebulagraph, year=2024；References 定位：PDF p.15，条目“NebulaGraph (2024). Nebulagraph launches industry-first graph rag: Retrieval-augmented generation with llm based on knowledge graphs. https://www.nebula-graph.io/posts/graph-RAG.”；正文 p.2 §1 Introduction 原文“...including LangChain (LangChain, 2024), LlamaIndex (LlamaIndex, 2024), NebulaGraph (NebulaGraph, 2024), and Neo4J (Neo4J, 2024).”复看结果：正文与 p.15 References 条目对应，机构/工具名加年份为作者-年份引用形式，非缺失文献。处置=REJECTED + final_action=null。
```

### C.17 review_item:P003_REV013（author_year_no_ref）

```
对象=review_item:P003_REV013（paper_id=P003）；告警=正文引用 neo4j 2024 在参考文献中找不到对应条目；metadata surname=neo4j, year=2024；References 定位：PDF p.15，条目“Neo4J (2024). Get started with graphrag: Neo4j’s ecosystem tools. https://neo4j.com/developer-blog/graphrag-ecosystem-tools/.”；正文 p.2 §1 Introduction 原文“...including LangChain (LangChain, 2024), LlamaIndex (LlamaIndex, 2024), NebulaGraph (NebulaGraph, 2024), and Neo4J (Neo4J, 2024).”复看结果：正文的“Neo4J, 2024”与 p.15 条目标题/年份匹配（大小写差异不构成缺失）。处置=REJECTED + final_action=null。
```

### C.18 review_item:P003_REV014（author_year_no_ref）

```
对象=review_item:P003_REV014（paper_id=P003）；告警=正文引用 openai 2023 在参考文献中找不到对应条目；metadata surname=openai, year=2023；References 定位：PDF p.15，条目“OpenAI (2023). Chatgpt: Gpt-4 language model.”；正文 p.3 §2.2 Using Knowledge Graphs with LLMs and RAG 原文“GraphRAG falls into a more recent body of research that use of LLMs for knowledge graph extraction (Ban et al., 2023; Melnyk et al., 2022; OpenAI, 2023; Tan et al., 2017; Trajanoska et al., 2023; Yao et al., 2023; Yates et al., 2007; Zhang et al., 2024a).”复看结果：正文明确以机构作者“OpenAI, 2023”引用并从 References p.15 找到对应条目；告警不成立。处置=REJECTED + final_action=null。
```

### C.19 review_item:P003_REV015（author_year_no_ref）

```
对象=review_item:P003_REV015（paper_id=P003）；告警=正文引用 louvain 2008 在参考文献中找不到对应条目；metadata surname=louvain, year=2008；正文 p.3 §2.2 原文“the ability to partition graphs into nested modular communities of closely related nodes (e.g., Louvain, Blondel et al. 2008; Leiden, Traag et al. 2019).”；References 定位：p.13 存在“Blondel, V. D., Guillaume, J.-L., Lambiotte, R., and Lefebvre, E. (2008). Fast unfolding of communities in large networks. Journal of statistical mechanics: theory and experiment, 2008(10):P10008.”。复看结果：“Louvain”是算法名称，紧邻的真实作者-年份引用为“Blondel et al. 2008”，对应参考文献条目存在且完整；告警把算法名当作者，所谓缺失不成立。处置=REJECTED + final_action=null。
```

### C.20 review_item:P003_REV016（author_year_no_ref）

```
对象=review_item:P003_REV016（paper_id=P003）；告警=正文引用 leiden 2019 在参考文献中找不到对应条目；metadata surname=leiden, year=2019；正文 p.3 §2.2 原文“...Louvain, Blondel et al. 2008; Leiden, Traag et al. 2019”；p.4 Figure 1 图注“Community detection (e.g., Leiden, Traag et al., 2019)”；p.5 §3.1.4“we use Leiden community detection (Traag et al., 2019) in a hierarchical manner”；p.19 Figure 4 图注“Leiden algorithm (Traag et al., 2019)”。References 定位：p.16 存在“Traag, V. A., Waltman, L., and Van Eck, N. J. (2019). From Louvain to Leiden: guaranteeing well-connected communities. Scientific Reports, 9(1).”。复看结果：“Leiden”是算法名，真实作者-年份“Traag et al. 2019”在正文多处出现且 References p.16 有对应条目；告警把算法名当作者，缺失不成立。处置=REJECTED + final_action=null。
```

### C.21 review_item:P003_REV017（author_year_no_ref）

```
对象=review_item:P003_REV017（paper_id=P003）；告警=正文引用 ragas 2023 在参考文献中找不到对应条目；metadata surname=ragas, year=2023；正文 p.4 §2.4 RAG evaluation criteria 原文“Some of these criteria are generic to vector RAG systems and not relevant to global sensemaking, such as ‘context relevance’, ‘faithfulness’, and ‘answer relevance’ (RAGAS, Es et al. 2023).”；References 定位：p.13 存在“Es, S., James, J., Espinosa-Anke, L., and Schockaert, S. (2023). Ragas: Automated evaluation of retrieval augmented generation. arXiv preprint arXiv:2309.15217.”。复看结果：“RAGAS”是对评测工具/论文的称呼，实际作者-年份引用为“Es et al. 2023”，References p.13 有对应条目；告警把工具名当作者，缺失不成立。处置=REJECTED + final_action=null。
```

### C.22 review_item:P003_REV018（author_year_no_ref）

```
对象=review_item:P003_REV018（paper_id=P003）；告警=正文引用 llm-as-a-judge 2024 在参考文献中找不到对应条目；metadata surname=llm-as-a-judge, year=2024；正文 p.2 §1 Introduction 原文“we developed a novel application of the LLM-as-a-judge technique (Zheng et al., 2024)”；p.4 §2.4 再次出现“LLM-as-a-judge, (Zheng et al., 2024)”。References 定位：p.17 存在“Zheng, L., Chiang, W.-L., Sheng, Y., Zhuang, S., Wu, Z., Zhuang, Y., Lin, Z., Li, Z., Li, D., Xing, E., et al. (2024). Judging llm-as-a-judge with mt-bench and chatbot arena. Advances in Neural Information Processing Systems, 36.”。复看结果：“LLM-as-a-judge”是技术名称，真实作者-年份引用为“Zheng et al., 2024”，References p.17 条目存在；告警把技术名当作者，缺失不成立。处置=REJECTED + final_action=null。
```

### C.23 review_item:P003_REV019（author_year_no_ref）

```
对象=review_item:P003_REV019（paper_id=P003）；告警=正文引用 hotpotqa 2018 在参考文献中找不到对应条目；metadata surname=hotpotqa, year=2018；正文 p.3 §2.3 原文“Many benchmark datasets for open-domain question answering exist, including HotPotQA (Yang et al., 2018)”；p.18 Appendix A.2 原文“in a sample dataset (HotPotQA, Yang et al., 2018)”及 Figure 3 图注也出现同引；References 定位：p.16 存在“Yang, Z., Qi, P., Zhang, S., Bengio, Y., Cohen, W. W., Salakhutdinov, R., and Manning, C. D. (2018). HotpotQA: A dataset for diverse, explainable multi-hop question answering. In Conference on Empirical Methods in Natural Language Processing (EMNLP).”。复看结果：“HotPotQA”是数据集名称，真实作者-年份“Yang et al., 2018”在正文多处出现且 References p.16 有对应条目；告警把数据集名当作者，缺失不成立。处置=REJECTED + final_action=null。
```

### C.24 review_item:P004_REV002（author_year_no_ref）

```
对象=review_item:P004_REV002（paper_id=P004）；告警=正文引用 joaquim 1979 在参考文献中找不到对应条目；元数据 surname=joaquim、year=1979；PDF 物理 p.20 Figure 3 示例支持段落原文“Luís Miguel Assunção Joaquim (born 5 March 1979 in Vila Franca de Xira, Lisbon), known as Alhandra, is a Portuguese retired footballer...”，p.21 Appendix A NER 结果列出“5 March 1979”，OpenIE 抽取含 ("Alhandra", "born on", "5 March 1979")，p.22 复现该示例段落；p.20 上下文说明该段是 MuSiQue 路径推理示例的 Wikipedia 式人物传记段落，不是文献引用。处置=REJECTED + final_action=null：joaquim 1979 是示例段落中人物姓名与出生年份被误识别为作者-年份引用，并非正文对参考文献的引用，告警不成立。
```

### C.25 review_item:P005_REV002（ref_entry_uncited）

```
对象=review_item:P005_REV002（paper_id=P005；Zotero PDF《Zhu 等 - 2025 - Knowledge Graph-Guided Retrieval Augmented Generation.pdf》）；告警=References 第23条（Li 2024）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.11（印刷页 8922）左栏第23条“Jiawei Li, Yizhe Yang, ... and Heyan Huang. 2024. Fundamental capabilities of large language models and their applications in domain scenarios: a survey. In ACL, pages 11116–11141...”（shadow P005_CITED023 同名）。核查正文 p.1–10（含实验表 p.6–p9）、附录 p.13、脚注及 References p.10–p12：p.1 原文“Recently, large language models (LLMs) (Li et al., 2024; Ren et al., 2024; Touvron et al., 2023; Brown et al., 2020)...”；p.9 又见“LLMs with Knowledge Graph LLM (Li et al., 2024; Ren et al., 2024)”。复看结果：正文以作者-年份“Li et al., 2024”实际引用了该多作者调查条目；该篇 2024 年 Li 条目中仅此条以“Li et al.”形式出现（另一条为两作者 Li and Li）。处置=REJECTED + final_action=null：告警“正文未找到对应引用标记”不成立。
```

### C.26 review_item:P005_REV003（ref_entry_uncited）

```
对象=review_item:P005_REV003（paper_id=P005）；告警=References 第24条（Li 2024）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.11（印刷页 8922）左栏第24条“Xianming Li and Jing Li. 2024. AoE: Angle-optimized embeddings for semantic textual similarity. In ACL, pages 1825–1839...”（shadow P005_CITED024 同名）。核查正文 p.1–10（含表格 p.6–p9）、附录 p.13、脚注及 References：p.2 §2.1 原文“embedding and ranking techniques (Nussbaum et al., 2024; Li and Li, 2024)”；p.3 §2.2“the similarity function s(·) employs an embedding model (Nussbaum et al., 2024; Li and Li, 2024)”；p.6 §3.1“mxbaiembed-large (Li and Li, 2024) as the embedding model”，p.9 亦见同类引用。复看结果：正文以“Li and Li, 2024”明确引用该两作者条目；未发现其他正文编号/表注形式另行指向，但作者-年份引用已充分。处置=REJECTED + final_action=null：告警“正文未找到对应引用标记”不成立。
```

### C.27 review_item:P005_REV004（author_year_no_ref）

```
对象=review_item:P005_REV004（paper_id=P005）；告警=正文引用 li 2024 在参考文献中找不到对应条目；metadata surname=li, year=2024, candidates=[“Fundamental capabilities...survey”, “AoE: Angle-optimized embeddings...”]；PDF p.11（印刷页 8922）References 同时存在两条 Li 2024：第23条“Jiawei Li ... 2024. Fundamental capabilities of large language models and their applications in domain scenarios: a survey. In ACL”；第24条“Xianming Li and Jing Li. 2024. AoE: Angle-optimized embeddings for semantic textual similarity. In ACL”。正文消歧（p.1–10、p.13）：p.1 与 p.9 的“Li et al., 2024”是多作者写法，对应第23条 Jiawei Li 等；p.2 §2.1、p.3 §2.2、p.6 §3.1、p.9 的“Li and Li, 2024”是两作者写法，对应第24条 Xianming Li and Jing Li，且 p.6 明说用作 embedding model 的 mxbaiembed-large 出自 Li and Li (2024)。复看结果：所谓“正文引用 li 2024”实际分别对应两条已存在的参考文献，不是缺失条目；双候选可由“et al.”与“and”及上下文唯一消歧。处置=REJECTED + final_action=null：告警“在参考文献中找不到对应条目”不成立。
```

### C.28 review_item:P006_REV002（ref_entry_uncited）

```
对象=review_item:P006_REV002（paper_id=P006；Zotero PDF《Guu 等 - 2020 - REALM Retrieval-Augmented Language Model Pre-Training.pdf》）；告警=References 第1条（Asai 1911）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.9 首条原文“Asai, A., Hashimoto, K., Hajishirzi, H., Socher, R., and Xiong, C. Learning to retrieve reasoning paths over wikipedia graph for question answering. arXiv preprint arXiv:1911.10470, 2019.”（实际出版年 2019；告警中的 1911 系 arXiv 编号 1911.10470 被误解析为年份，非真实年份）；正文定位：PDF p.2 §1 原文“or implement retrieval in a more heuristic fashion (Lee et al., 2019; Min et al., 2019a; Asai et al., 2019).”，p.6 §4.2 原文“PathRetriever (Asai et al., 2019) in Table 1 are in this category.”，p.7 Table 1 列“PathRetriever (Asai et al., 2019)”并见正文“Compared to other retrieval-based systems (Asai et al., 2019; Min et al., 2019a;b)”。核验结论=正文多处确有 Asai et al., 2019 的作者-年份引用标记且 References 存在对应条目，告警“在正文未找到对应引用标记、未建 CITES”的判定不成立。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.29 review_item:P006_REV003（ref_entry_uncited）

```
对象=review_item:P006_REV003（paper_id=P006）；告警=References 第12条（Joshi 1907）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.9 条目“Joshi, M., Chen, D., Liu, Y., Weld, D. S., Zettlemoyer, L., and Levy, O. SpanBERT: Improving pre-training by representing and predicting spans. arXiv preprint arXiv:1907.10529, 2019.”（实际出版年 2019；告警中的 1907 系 arXiv 编号 1907.10529 被误解析为年份）；正文定位：PDF p.8 §4.5 Analysis 原文“random span masking proposed by SpanBERT (Joshi et al., 2019).”及“be impactful in previous work with standard BERT training (Joshi et al., 2019), it is crucial for REALM.”。核验结论=正文确有 Joshi et al., 2019 的作者-年份引用标记且 References 存在对应条目，告警“未找到引用标记”不成立。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.30 review_item:P006_REV004（ref_entry_uncited）

```
对象=review_item:P006_REV004（paper_id=P006）；告警=References 第13条（Khandelwal 1911）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.9 条目“Khandelwal, U., Levy, O., Jurafsky, D., Zettlemoyer, L., and Lewis, M. Generalization through memorization: Nearest neighbor language models. ArXiv, abs/1911.00172, 2019.”（实际出版年 2019；告警中的 1911 系 arXiv 编号 1911.00172 被误解析为年份）；正文定位：PDF p.2 §1 原文“In the language modeling literature, the k-Nearest Neighbor Language Model (Khandelwal et al., 2019) (kNN-LM) retrieves similar LM examples to improve memorization.”。核验结论=正文确有 Khandelwal et al., 2019 的作者-年份引用标记且 References 存在对应条目，告警不成立。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.31 review_item:P006_REV005（ref_entry_uncited）

```
对象=review_item:P006_REV005（paper_id=P006）；告警=References 第19条（Lewis 1910）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.9 条目“Lewis, M., Liu, Y., Goyal, N., Ghazvininejad, M., Mohamed, A., Levy, O., Stoyanov, V., and Zettlemoyer, L. Bart: Denoising sequence-to-sequence pre-training for natural language generation, translation, and comprehension. ArXiv, abs/1910.13461, 2019.”（实际出版年 2019；告警中的 1910 系 arXiv 编号 1910.13461 被误解析为年份）；正文定位：PDF p.3 §1 原文“apply a sequence-to-sequence model on x to directly generate y token-by-token (Lewis et al., 2019; Raffel et al., 2019).”。核验结论=正文确有 Lewis et al., 2019 的作者-年份引用标记且 References 存在对应条目，告警不成立。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.32 review_item:P006_REV006（ref_entry_uncited）

```
对象=review_item:P006_REV006（paper_id=P006）；告警=References 第20条（Liu 1907）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.10 条目“Liu, Y., Ott, M., Goyal, N., Du, J., Joshi, M., Chen, D., Levy, O., Lewis, M., Zettlemoyer, L., and Stoyanov, V. Roberta: A robustly optimized bert pretraining approach. arXiv preprint arXiv:1907.11692, 2019.”（实际出版年 2019；告警中的 1907 系 arXiv 编号 1907.11692 被误解析为年份）；正文定位：PDF p.1 §1 原文“models such as BERT (Devlin et al., 2018), RoBERTa (Liu et al., 2019) and T5 (Raffel et al., 2019)”，p.7 §4.3 原文“(2) CC-News, our reproduction of the corpus of English news proposed by Liu et al. (2019).”。核验结论=正文两处确有 Liu et al., 2019 的作者-年份引用标记且 References 存在对应条目，告警不成立。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.33 review_item:P006_REV007（ref_entry_uncited）

```
对象=review_item:P006_REV007（paper_id=P006）；告警=References 第22条（Mikolov 2013b）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.10 条目“Mikolov, T., Sutskever, I., Chen, K., Corrado, G. S., and Dean, J. Distributed representations of words and phrases and their compositionality. In Advances in neural information processing systems, pp. 3111–3119, 2013b.”（同页另有 2013a 条目）；正文定位：PDF p.8 §5 Discussion and Related Work 原文“Examples of this progression include models that condition on surrounding words (Mikolov et al., 2013a;b)”。核验结论=正文以 Mikolov et al., 2013a;b 同时引用两篇 2013 年条目（分别对应 References 的 2013a 与 2013b），Mikolov 2013b 确有引用标记且 References 存在对应条目，告警不成立。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.34 review_item:P006_REV008（ref_entry_uncited）

```
对象=review_item:P006_REV008（paper_id=P006）；告警=References 第24条（Min 1909）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.10 条目“Min, S., Chen, D., Hajishirzi, H., and Zettlemoyer, L. A discrete hard em approach for weakly supervised question answering. arXiv preprint arXiv:1909.04849, 2019a.”（实际出版年 2019；告警中的 1909 系 arXiv 编号 1909.04849 被误解析为年份）；正文定位：PDF p.2 §1 原文“(Lee et al., 2019; Min et al., 2019a; Asai et al., 2019).”，p.6 §4.2 原文“HardEM (Min et al., 2019a)”，p.7 Table 1 列“HardEM (Min et al., 2019a) Sparse Retr.+Transformer BERT - 20.7 25.7 110m”并见“Other retrieval-based systems (Asai et al., 2019; Min et al., 2019a;b)”。核验结论=正文多处确有 Min et al., 2019a 的引用标记且 References 存在对应条目（2019a），告警不成立。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.35 review_item:P006_REV009（ref_entry_uncited）

```
对象=review_item:P006_REV009（paper_id=P006）；告警=References 第25条（Min 1911）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.10 条目“Min, S., Chen, D., Zettlemoyer, L., and Hajishirzi, H. Knowledge guided text retrieval and reading for open domain question answering. arXiv preprint arXiv:1911.03868, 2019b.”（实际出版年 2019；告警中的 1911 系 arXiv 编号 1911.03868 被误解析为年份）；正文定位：PDF p.6 §4.2 原文“GraphRetriever (Min et al., 2019b)”，p.7 Table 1 列“GraphRetriever (Min et al., 2019b) GraphRetriever+Transformer BERT 28.1 - - 110m”并见“Min et al., 2019a;b”。核验结论=正文确有 Min et al., 2019b 的引用标记且 References 存在对应条目（2019b），告警不成立。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.36 review_item:P006_REV010（ref_entry_uncited）

```
对象=review_item:P006_REV010（paper_id=P006）；告警=References 第28条（Petroni 1909）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.10 条目“Petroni, F., Rocktaschel, T., Lewis, P., Bakhtin, A., Wu, Y., Miller, A. H., and Riedel, S. Language models as knowledge bases? arXiv preprint arXiv:1909.01066, 2019.”（实际出版年 2019；告警中的 1909 系 arXiv 编号 1909.01066 被误解析为年份）；正文定位：PDF p.1 §1 原文“models such as BERT (Devlin et al., 2018), RoBERTa (Liu et al., 2019) and T5 (Raffel et al., 2019) store a surprising amount of world knowledge, acquired from the massive text corpora they are trained on (Petroni et al., 2019).”。核验结论=正文确有 Petroni et al., 2019 的作者-年份引用标记且 References 存在对应条目，告警不成立。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.37 review_item:P006_REV011（ref_entry_uncited）

```
对象=review_item:P006_REV011（paper_id=P006）；告警=References 第31条（Raffel 1910）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.10 条目“Raffel, C., Shazeer, N., Roberts, A., Lee, K., Narang, S., Matena, M., Zhou, Y., Li, W., and Liu, P. J. Exploring the limits of transfer learning with a unified text-to-text transformer. arXiv preprint arXiv:1910.10683, 2019.”（实际出版年 2019；告警中的 1910 系 arXiv 编号 1910.10683 被误解析为年份）；正文定位：PDF p.1 §1 原文“RoBERTa (Liu et al., 2019) and T5 (Raffel et al., 2019)”，p.3 原文“(Lewis et al., 2019; Raffel et al., 2019)”，p.6 §4.2 原文“using T5 (Raffel et al., 2019)”。核验结论=正文多处确有 Raffel et al., 2019 的作者-年份引用标记且 References 存在对应条目，告警不成立。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.38 review_item:P006_REV012（ref_entry_uncited）

```
对象=review_item:P006_REV012（paper_id=P006）；告警=References 第33条（Rajpurkar 2018）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.10 条目“Rajpurkar, P., Jia, R., and Liang, P. Know what you don’t know: Unanswerable questions for squad. arXiv preprint arXiv:1806.03822, 2018.”（同页另有 Rajpurkar et al., 2016 的 SQuAD 条目）；正文定位：PDF p.2 §1 原文“unlike traditional reading comprehension (RC) tasks such as SQuAD (Rajpurkar et al., 2016; 2018).”。核验结论=正文以 Rajpurkar et al., 2016; 2018 并列引用，覆盖 2018 年条目（SQuAD 2.0），References 存在对应条目，告警“未找到引用标记”不成立。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.39 review_item:P006_REV013（author_year_no_ref）

```
对象=review_item:P006_REV013（paper_id=P006；Zotero PDF《Guu 等 - 2020 - REALM Retrieval-Augmented Language Model Pre-Training.pdf》）；告警=正文引用 liu 2019 在参考文献中找不到对应条目；正文定位：PDF p.1 §1 原文“models such as BERT (Devlin et al., 2018), RoBERTa (Liu et al., 2019) and T5 (Raffel et al., 2019)”；References 定位：PDF p.10 条目“Liu, Y., Ott, M., Goyal, N., Du, J., Joshi, M., Chen, D., Levy, O., Lewis, M., Zettlemoyer, L., and Stoyanov, V. Roberta: A robustly optimized bert pretraining approach. arXiv preprint arXiv:1907.11692, 2019.”（对应抽取条目 P006_CITED020，告警/元数据中的 position 为抽取器按 References 块顺序的编号，非 PDF 印刷编号——本篇 References 按作者字母序排列、无印刷编号）。核验结论=正文确以作者-年份引用该文献且 References 存在同作者同年条目，告警“在参考文献中找不到对应条目”不成立（未建 CITES 系抽取匹配遗漏）。处置=REJECTED + final_action=null。
```

### C.40 review_item:P006_REV014（author_year_no_ref）

```
对象=review_item:P006_REV014（paper_id=P006；Zotero PDF《Guu 等 - 2020 - REALM Retrieval-Augmented Language Model Pre-Training.pdf》）；告警=正文引用 raffel 2019 在参考文献中找不到对应条目；正文定位：PDF p.1 §1 原文“RoBERTa (Liu et al., 2019) and T5 (Raffel et al., 2019)”及 p.3 原文“(Lewis et al., 2019; Raffel et al., 2019)”；References 定位：PDF p.10 条目“Raffel, C., Shazeer, N., Roberts, A., Lee, K., Narang, S., Matena, M., Zhou, Y., Li, W., and Liu, P. J. Exploring the limits of transfer learning with a unified text-to-text transformer. arXiv preprint arXiv:1910.10683, 2019.”（对应抽取条目 P006_CITED031，告警/元数据中的 position 为抽取器按 References 块顺序的编号，非 PDF 印刷编号——本篇 References 按作者字母序排列、无印刷编号）。核验结论=正文确以作者-年份引用该文献且 References 存在同作者同年条目，告警“在参考文献中找不到对应条目”不成立（未建 CITES 系抽取匹配遗漏）。处置=REJECTED + final_action=null。
```

### C.41 review_item:P006_REV015（author_year_no_ref）

```
对象=review_item:P006_REV015（paper_id=P006；Zotero PDF《Guu 等 - 2020 - REALM Retrieval-Augmented Language Model Pre-Training.pdf》）；告警=正文引用 petroni 2019 在参考文献中找不到对应条目；正文定位：PDF p.1 §1 原文“acquired from the massive text corpora they are trained on (Petroni et al., 2019).”；References 定位：PDF p.10 条目“Petroni, F., Rocktaschel, T., Lewis, P., Bakhtin, A., Wu, Y., Miller, A. H., and Riedel, S. Language models as knowledge bases? arXiv preprint arXiv:1909.01066, 2019.”（对应抽取条目 P006_CITED028，告警/元数据中的 position 为抽取器按 References 块顺序的编号，非 PDF 印刷编号——本篇 References 按作者字母序排列、无印刷编号）。核验结论=正文确以作者-年份引用该文献且 References 存在同作者同年条目，告警“在参考文献中找不到对应条目”不成立（未建 CITES 系抽取匹配遗漏）。处置=REJECTED + final_action=null。
```

### C.42 review_item:P006_REV016（author_year_no_ref）

```
对象=review_item:P006_REV016（paper_id=P006；Zotero PDF《Guu 等 - 2020 - REALM Retrieval-Augmented Language Model Pre-Training.pdf》）；告警=正文引用 khandelwal 2019 在参考文献中找不到对应条目；正文定位：PDF p.2 §1 原文“the k-Nearest Neighbor Language Model (Khandelwal et al., 2019) (kNN-LM) retrieves similar LM examples to improve memorization.”；References 定位：PDF p.9 条目“Khandelwal, U., Levy, O., Jurafsky, D., Zettlemoyer, L., and Lewis, M. Generalization through memorization: Nearest neighbor language models. ArXiv, abs/1911.00172, 2019.”（对应抽取条目 P006_CITED013，告警/元数据中的 position 为抽取器按 References 块顺序的编号，非 PDF 印刷编号——本篇 References 按作者字母序排列、无印刷编号）。核验结论=正文确以作者-年份引用该文献且 References 存在同作者同年条目，告警“在参考文献中找不到对应条目”不成立（未建 CITES 系抽取匹配遗漏）。处置=REJECTED + final_action=null。
```

### C.43 review_item:P006_REV017（author_year_no_ref）

```
对象=review_item:P006_REV017（paper_id=P006；Zotero PDF《Guu 等 - 2020 - REALM Retrieval-Augmented Language Model Pre-Training.pdf》）；告警=正文引用 min 2019a 在参考文献中找不到对应条目；正文定位：PDF p.2 §1 原文“(Lee et al., 2019; Min et al., 2019a; Asai et al., 2019).”及 p.6 §4.2“HardEM (Min et al., 2019a)”、p.7 Table 1“HardEM (Min et al., 2019a)”；References 定位：PDF p.10 条目“Min, S., Chen, D., Hajishirzi, H., and Zettlemoyer, L. A discrete hard em approach for weakly supervised question answering. arXiv preprint arXiv:1909.04849, 2019a.”（对应抽取条目 P006_CITED024，告警/元数据中的 position 为抽取器按 References 块顺序的编号，非 PDF 印刷编号——本篇 References 按作者字母序排列、无印刷编号）。核验结论=正文确以作者-年份引用该文献且 References 存在同作者同年条目，告警“在参考文献中找不到对应条目”不成立（未建 CITES 系抽取匹配遗漏）。处置=REJECTED + final_action=null。
```

### C.44 review_item:P006_REV018（author_year_no_ref）

```
对象=review_item:P006_REV018（paper_id=P006；Zotero PDF《Guu 等 - 2020 - REALM Retrieval-Augmented Language Model Pre-Training.pdf》）；告警=正文引用 asai 2019 在参考文献中找不到对应条目；正文定位：PDF p.2 §1 原文“(Lee et al., 2019; Min et al., 2019a; Asai et al., 2019).”及 p.6 §4.2“PathRetriever (Asai et al., 2019) in Table 1 are in this category.”、p.7 Table 1“PathRetriever (Asai et al., 2019)”；References 定位：PDF p.9 首条“Asai, A., Hashimoto, K., Hajishirzi, H., Socher, R., and Xiong, C. Learning to retrieve reasoning paths over wikipedia graph for question answering. arXiv preprint arXiv:1911.10470, 2019.”（对应抽取条目 P006_CITED001，告警/元数据中的 position 为抽取器按 References 块顺序的编号，非 PDF 印刷编号——本篇 References 按作者字母序排列、无印刷编号）。核验结论=正文确以作者-年份引用该文献且 References 存在同作者同年条目，告警“在参考文献中找不到对应条目”不成立（未建 CITES 系抽取匹配遗漏）。处置=REJECTED + final_action=null。
```

### C.45 review_item:P006_REV019（author_year_no_ref）

```
对象=review_item:P006_REV019（paper_id=P006；Zotero PDF《Guu 等 - 2020 - REALM Retrieval-Augmented Language Model Pre-Training.pdf》）；告警=正文引用 lewis 2019 在参考文献中找不到对应条目；正文定位：PDF p.3 §1 原文“(Lewis et al., 2019; Raffel et al., 2019)”；References 定位：PDF p.9 条目“Lewis, M., Liu, Y., Goyal, N., Ghazvininejad, M., Mohamed, A., Levy, O., Stoyanov, V., and Zettlemoyer, L. Bart: Denoising sequence-to-sequence pre-training for natural language generation, translation, and comprehension. ArXiv, abs/1910.13461, 2019.”（对应抽取条目 P006_CITED019，告警/元数据中的 position 为抽取器按 References 块顺序的编号，非 PDF 印刷编号——本篇 References 按作者字母序排列、无印刷编号）。核验结论=正文确以作者-年份引用该文献且 References 存在同作者同年条目，告警“在参考文献中找不到对应条目”不成立（未建 CITES 系抽取匹配遗漏）。处置=REJECTED + final_action=null。
```

### C.46 review_item:P006_REV020（author_year_no_ref）

```
对象=review_item:P006_REV020（paper_id=P006；Zotero PDF《Guu 等 - 2020 - REALM Retrieval-Augmented Language Model Pre-Training.pdf》）；告警=正文引用 min 2019b 在参考文献中找不到对应条目；正文定位：PDF p.6 §4.2 原文“GraphRetriever (Min et al., 2019b)”及 p.7 Table 1“GraphRetriever (Min et al., 2019b)”、正文“Min et al., 2019a;b”；References 定位：PDF p.10 条目“Min, S., Chen, D., Zettlemoyer, L., and Hajishirzi, H. Knowledge guided text retrieval and reading for open domain question answering. arXiv preprint arXiv:1911.03868, 2019b.”（对应抽取条目 P006_CITED025，告警/元数据中的 position 为抽取器按 References 块顺序的编号，非 PDF 印刷编号——本篇 References 按作者字母序排列、无印刷编号）。核验结论=正文确以作者-年份引用该文献且 References 存在同作者同年条目，告警“在参考文献中找不到对应条目”不成立（未建 CITES 系抽取匹配遗漏）。处置=REJECTED + final_action=null。
```

### C.47 review_item:P006_REV021（author_year_no_ref）

```
对象=review_item:P006_REV021（paper_id=P006；Zotero PDF《Guu 等 - 2020 - REALM Retrieval-Augmented Language Model Pre-Training.pdf》）；告警=正文引用 joshi 2019 在参考文献中找不到对应条目；正文定位：PDF p.8 §4.5 Analysis 原文“random span masking proposed by SpanBERT (Joshi et al., 2019).”；References 定位：PDF p.9 条目“Joshi, M., Chen, D., Liu, Y., Weld, D. S., Zettlemoyer, L., and Levy, O. SpanBERT: Improving pre-training by representing and predicting spans. arXiv preprint arXiv:1907.10529, 2019.”（对应抽取条目 P006_CITED012，告警/元数据中的 position 为抽取器按 References 块顺序的编号，非 PDF 印刷编号——本篇 References 按作者字母序排列、无印刷编号）。核验结论=正文确以作者-年份引用该文献且 References 存在同作者同年条目，告警“在参考文献中找不到对应条目”不成立（未建 CITES 系抽取匹配遗漏）。处置=REJECTED + final_action=null。
```

### C.48 review_item:P007_REV002（ref_entry_uncited）

```
对象=review_item:P007_REV002（paper_id=P007；Zotero PDF《Asai 等 - 2024 - SELF-RAG LEARNING TO RETRIEVE, GENERATE, AND CRITIQUE THROUGH SELF-REFLECTION.pdf》）；告警=References 第17条（Keskar 1909）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.11 条目“Nitish Shirish Keskar, Bryan McCann, Lav R Varshney, Caiming Xiong, and Richard Socher. Ctrl: A conditional transformer language model for controllable generation. arXiv preprint arXiv:1909.05858, 2019.”（实际出版年 2019；告警中的 1909 系 arXiv 编号 1909.05858 被误解析为年份）；正文定位：PDF p.2 §1 原文“(Lu et al., 2022; Keskar et al., 2019)”，p.5 §3.2.2 原文“(Keskar et al., 2019; Lu et al., 2022; Korbak et al., 2023)”。核验结论=正文两处确有 Keskar et al., 2019 的作者-年份引用标记且 References 存在对应条目，告警不成立。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.49 review_item:P007_REV003（ref_entry_uncited）

```
对象=review_item:P007_REV003（paper_id=P007）；告警=References 第34条（arXiv:2303.08774 2023）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.12 条目“OpenAI. Gpt-4 technical report. arXiv preprint arXiv:2303.08774, 2023. URL https://arxiv.org/abs/2303.08774.”；正文定位：PDF p.2 §1 原文“(i.e., GPT-4; OpenAI 2023)”，p.4 §3.2.1 原文“A state-of-the-art LLM like GPT-4 (OpenAI, 2023) can be effectively used to generate such feedback”。核验结论=告警把 OpenAI 条目的 arXiv 编号误当作作者姓（surname=arXiv:2303.08774）；该文献在正文以“OpenAI 2023”/“OpenAI, 2023”被引用，且 References 存在对应条目，告警“未找到引用标记”不成立。处置=REJECTED + final_action=null。
```

### C.50 review_item:P007_REV004（ref_entry_uncited）

```
对象=review_item:P007_REV004（paper_id=P007）；告警=References 第53条（Ziegler 1909）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.14 条目“Daniel M Ziegler, Nisan Stiennon, Jeffrey Wu, Tom B Brown, Alec Radford, Dario Amodei, Paul Christiano, and Geoffrey Irving. Fine-tuning language models from human preferences. arXiv preprint arXiv:1909.08593, 2019.”（实际出版年 2019；告警中的 1909 系 arXiv 编号 1909.08593 被误解析为年份）；正文定位：PDF p.2 §1 原文“Reflection tokens, inspired by reward models used in reinforcement learning (Ziegler et al., 2019; Ouyang et al., 2022)”。核验结论=正文确有 Ziegler et al., 2019 的作者-年份引用标记且 References 存在对应条目，告警不成立。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.51 review_item:P007_REV005（author_year_no_ref）

```
对象=review_item:P007_REV005（paper_id=P007；Zotero PDF《Asai 等 - 2024 - SELF-RAG LEARNING TO RETRIEVE, GENERATE, AND CRITIQUE THROUGH SELF-REFLECTION.pdf》）；告警=正文引用 ziegler 2019 在参考文献中找不到对应条目；正文定位：PDF p.2 §1 原文“inspired by reward models used in reinforcement learning (Ziegler et al., 2019; Ouyang et al., 2022)”；References 定位：PDF p.14 条目“Daniel M Ziegler, Nisan Stiennon, Jeffrey Wu, Tom B Brown, Alec Radford, Dario Amodei, Paul Christiano, and Geoffrey Irving. Fine-tuning language models from human preferences. arXiv preprint arXiv:1909.08593, 2019.”。核验结论=正文确以作者-年份引用该文献且 References 存在同作者同年条目，告警“在参考文献中找不到对应条目”不成立（未建 CITES 系抽取匹配遗漏）。处置=REJECTED + final_action=null。
```

### C.52 review_item:P007_REV006（author_year_no_ref）

```
对象=review_item:P007_REV006（paper_id=P007；Zotero PDF《Asai 等 - 2024 - SELF-RAG LEARNING TO RETRIEVE, GENERATE, AND CRITIQUE THROUGH SELF-REFLECTION.pdf》）；告警=正文引用 openai 2023 在参考文献中找不到对应条目；正文定位：PDF p.2 §1 原文“(i.e., GPT-4; OpenAI 2023)”及 p.4 §3.2.1“A state-of-the-art LLM like GPT-4 (OpenAI, 2023)”；References 定位：PDF p.12 条目“OpenAI. Gpt-4 technical report. arXiv preprint arXiv:2303.08774, 2023. URL https://arxiv.org/abs/2303.08774.”。核验结论=正文确以作者-年份引用该文献且 References 存在同作者同年条目，告警“在参考文献中找不到对应条目”不成立（未建 CITES 系抽取匹配遗漏）。处置=REJECTED + final_action=null。
```

### C.53 review_item:P007_REV007（author_year_no_ref）

```
对象=review_item:P007_REV007（paper_id=P007；Zotero PDF《Asai 等 - 2024 - SELF-RAG LEARNING TO RETRIEVE, GENERATE, AND CRITIQUE THROUGH SELF-REFLECTION.pdf》）；告警=正文引用 keskar 2019 在参考文献中找不到对应条目；正文定位：PDF p.2 §1 原文“(Lu et al., 2022; Keskar et al., 2019)”及 p.5 §3.2.2“(Keskar et al., 2019; Lu et al., 2022; Korbak et al., 2023)”；References 定位：PDF p.11 条目“Nitish Shirish Keskar, Bryan McCann, Lav R Varshney, Caiming Xiong, and Richard Socher. Ctrl: A conditional transformer language model for controllable generation. arXiv preprint arXiv:1909.05858, 2019.”。核验结论=正文确以作者-年份引用该文献且 References 存在同作者同年条目，告警“在参考文献中找不到对应条目”不成立（未建 CITES 系抽取匹配遗漏）。处置=REJECTED + final_action=null。
```

### C.54 review_item:P007_REV008（author_year_no_ref）

```
对象=review_item:P007_REV008（paper_id=P007；Zotero PDF《Asai 等 - 2024 - SELF-RAG LEARNING TO RETRIEVE, GENERATE, AND CRITIQUE THROUGH SELF-REFLECTION.pdf》）；告警=正文引用 petroni 2021 在参考文献中找不到对应条目；正文定位：PDF p.7 §4.3 原文“knowledge-intensive datasets (Petroni et al., 2021; Stelmakh et al., 2022; Mihaylov et al., 2018)”及 p.17 原文“the KILT benchmark (Petroni et al., 2021)”；References 定位：PDF p.12–13 条目“Fabio Petroni, Aleksandra Piktus, Angela Fan, Patrick Lewis, Majid Yazdani, Nicola De Cao, James Thorne, Yacine Jernite, Vladimir Karpukhin, Jean Maillard, Vassilis Plachouras, Tim Rocktaschel, and Sebastian Riedel. KILT: a benchmark for knowledge intensive language tasks. In Proceedings of the 2021 Conference of the North American Chapter of the Association for Computational Linguistics: Human Language Technologies, 2021.”。核验结论=正文确以作者-年份引用该文献且 References 存在同作者同年条目，告警“在参考文献中找不到对应条目”不成立（未建 CITES 系抽取匹配遗漏）。处置=REJECTED + final_action=null。
```

### C.55 review_item:P007_REV009（author_year_no_ref）

```
对象=review_item:P007_REV009（paper_id=P007；Zotero PDF《Asai 等 - 2024 - SELF-RAG LEARNING TO RETRIEVE, GENERATE, AND CRITIQUE THROUGH SELF-REFLECTION.pdf》）；告警=正文引用 moreira 1980 在参考文献中找不到对应条目；PDF 核验：PDF p.24 Table 6（表题“Examples of human evaluation results”）示例输出原文“Reference [1] Ronaldo de Assis Moreira (born 21 March 1980), commonly known as Ronaldinho Gauc ho or simply Ronaldinho, is a Brazilian retired professional footballer…”（位于 Table 6（p.24，表题“Examples of human evaluation results”））。核验结论=该处为 Table 6（p.24，表题“Examples of human evaluation results”） 示例中检索到的参考段落文本（人名+出生年份/机构+时间片段），不是作者-年份文献引用标记；本篇 References（PDF p.10–14）按作者字母序排列的正式文献表无 Moreira 1980 条目。处置=REJECTED + final_action=null：告警系把示例文本中的人名/年份误识别为文献引用，所告“找不到对应条目”不成立。
```

### C.56 review_item:P007_REV010（author_year_no_ref）

```
对象=review_item:P007_REV010（paper_id=P007；Zotero PDF《Asai 等 - 2024 - SELF-RAG LEARNING TO RETRIEVE, GENERATE, AND CRITIQUE THROUGH SELF-REFLECTION.pdf》）；告警=正文引用 bodrov 1948 在参考文献中找不到对应条目；PDF 核验：PDF p.24 Table 6（表题“Examples of human evaluation results”）示例输出原文“Input Tell me a bio about Sergei Bodrov (Bio) Output … Reference [1] Sergei Vladimirovich Bodrov (born June 28, 1948) is a Russian film director, screenwriter, and producer.”（位于 Table 6（p.24，表题“Examples of human evaluation results”））。核验结论=该处为 Table 6（p.24，表题“Examples of human evaluation results”） 示例中检索到的参考段落文本（人名+出生年份/机构+时间片段），不是作者-年份文献引用标记；本篇 References（PDF p.10–14）按作者字母序排列的正式文献表无 Bodrov 1948 条目。处置=REJECTED + final_action=null：告警系把示例文本中的人名/年份误识别为文献引用，所告“找不到对应条目”不成立。
```

### C.57 review_item:P007_REV011（author_year_no_ref）

```
对象=review_item:P007_REV011（paper_id=P007；Zotero PDF《Asai 等 - 2024 - SELF-RAG LEARNING TO RETRIEVE, GENERATE, AND CRITIQUE THROUGH SELF-REFLECTION.pdf》）；告警=正文引用 holdings 2016 在参考文献中找不到对应条目；PDF 核验：PDF p.25 Table 7 示例参考段落原文“…he was replaced in the role by Alison Rose Reference [2] Holdings (from August 2016); and the Council of the University of Buckingham (from July 2017).”（位于 Table 7（p.25，表题“Examples of outputs”））。核验结论=该处为 Table 7（p.25，表题“Examples of outputs”） 示例中检索到的参考段落文本（人名+出生年份/机构+时间片段），不是作者-年份文献引用标记；本篇 References（PDF p.10–14）按作者字母序排列的正式文献表无 Holdings 2016 条目。处置=REJECTED + final_action=null：告警系把示例文本中的人名/年份误识别为文献引用，所告“找不到对应条目”不成立。
```

### C.58 review_item:P007_REV012（author_year_no_ref）

```
对象=review_item:P007_REV012（paper_id=P007；Zotero PDF《Asai 等 - 2024 - SELF-RAG LEARNING TO RETRIEVE, GENERATE, AND CRITIQUE THROUGH SELF-REFLECTION.pdf》）；告警=正文引用 buckingham 2017 在参考文献中找不到对应条目；PDF 核验：PDF p.25 Table 7 示例参考段落原文“…the Council of the University of Buckingham (from July 2017).”（位于 Table 7（p.25，表题“Examples of outputs”））。核验结论=该处为 Table 7（p.25，表题“Examples of outputs”） 示例中检索到的参考段落文本（人名+出生年份/机构+时间片段），不是作者-年份文献引用标记；本篇 References（PDF p.10–14）按作者字母序排列的正式文献表无 Buckingham 2017 条目。处置=REJECTED + final_action=null：告警系把示例文本中的人名/年份误识别为文献引用，所告“找不到对应条目”不成立。
```

### C.59 review_item:P007_REV013（author_year_no_ref）

```
对象=review_item:P007_REV013（paper_id=P007；Zotero PDF《Asai 等 - 2024 - SELF-RAG LEARNING TO RETRIEVE, GENERATE, AND CRITIQUE THROUGH SELF-REFLECTION.pdf》）；告警=正文引用 tapner 1959 在参考文献中找不到对应条目；PDF 核验：PDF p.25 Table 7 示例输出原文“Input Tell me a bio about Rory Tapner… Rory Tapner (born 30 September 1959) is a UK businessman…”（位于 Table 7（p.25，表题“Examples of outputs”））。核验结论=该处为 Table 7（p.25，表题“Examples of outputs”） 示例中检索到的参考段落文本（人名+出生年份/机构+时间片段），不是作者-年份文献引用标记；本篇 References（PDF p.10–14）按作者字母序排列的正式文献表无 Tapner 1959 条目。处置=REJECTED + final_action=null：告警系把示例文本中的人名/年份误识别为文献引用，所告“找不到对应条目”不成立。
```

### C.60 review_item:P007_REV014（author_year_no_ref）

```
对象=review_item:P007_REV014（paper_id=P007；Zotero PDF《Asai 等 - 2024 - SELF-RAG LEARNING TO RETRIEVE, GENERATE, AND CRITIQUE THROUGH SELF-REFLECTION.pdf》）；告警=正文引用 venugopal 1960 在参考文献中找不到对应条目；PDF 核验：PDF p.25 Table 7 示例输出原文“Input Tell me a bio about G. Venugopa… G. Venugopal (born 10 December 1960) is an Indian playback singer…”（位于 Table 7（p.25，表题“Examples of outputs”））。核验结论=该处为 Table 7（p.25，表题“Examples of outputs”） 示例中检索到的参考段落文本（人名+出生年份/机构+时间片段），不是作者-年份文献引用标记；本篇 References（PDF p.10–14）按作者字母序排列的正式文献表无 Venugopal 1960 条目。处置=REJECTED + final_action=null：告警系把示例文本中的人名/年份误识别为文献引用，所告“找不到对应条目”不成立。
```

### C.61 review_item:P007_REV015（numeric_multiple_problems）

```
对象=review_item:P007_REV015（paper_id=P007；Zotero PDF《Asai 等 - 2024 - SELF-RAG LEARNING TO RETRIEVE, GENERATE, AND CRITIQUE THROUGH SELF-REFLECTION.pdf》）；告警=该篇有 2 个数字引用编号，但参考文献编号无法建立映射，全部未建边；元数据 numbers=[1, 2]、problems=[]，须逐数字解释。PDF 核验：本篇正文（PDF p.1–10）采用 ICLR 作者-年份引用格式（如 p.2“Lu et al., 2022; Keskar et al., 2019”、p.4“GPT-4 (OpenAI, 2023)”），References（PDF p.10–14）按作者字母序排列且无印刷编号；数字方括号分别出现于三个表格示例：① p.23 Table 5（表题“Full list of instructions used during zero-shot evaluations”）的 ASQA (baseline) 指令原文“When citing several search results, use [1][2][3].”——这是提示词中的引用格式说明；② p.24 Table 6（表题“Examples of human evaluation results”）中各示例的“<p>Reference [1]<p>”与“Reference [1] …”——表示该示例检索到的第 1 条参考段落；③ p.25 Table 7（表题“Examples of outputs”）中的“<p>Reference [1]<p>”“<p>Reference [2]<p>”“Reference [1] …”“Reference [2] …”，以及 ASQA 示例输出中的“[2]”引用标记——数字 1 表示示例检索到的第 1 条参考段落、数字 2 表示第 2 条参考段落或输出中指向 Reference [2] 的行内引用标记（如“made Sunday the seventh day of the week.[2]”）。核验结论=数字 1、2 均非参考文献表的印刷编号，本篇不存在数字编号文献引用体系，告警系把表格示例中的 Reference 段落标号/行内示例引用误识别为数字文献引用；[1]、[2] 无可映射的参考文献编号。处置=REJECTED + final_action=null。
```

### C.62 review_item:P008_REV002（ref_entry_uncited）

```
对象=review_item:P008_REV002（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=References 第34条（Cappuzzo 2024）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.55 条目“[34] Riccardo Cappuzzo, Saravanan Thirumuruganathan, and Paolo Papotti. Relational data imputation with graph neural networks. In EDBT/ICDT 2024, 27th International Conference on Extending Database Technology, 2024.”（本篇 References 为连续数字编号 [1]–[573]，PDF p.53–88）；正文定位：PDF p.6 Table 1 “Data Imputation” 行 References 列“[557, 497, 451, 34]”（目视核对行对齐，下同）（Table 1 图注“Summary of Task Applications and Exemplary Queries for GraphRAG in each domain.”，其 References 列逐任务列出所引文献编号）。核验结论=正文 p.6 Table 1 的 References 列确以数字 [34] 引用该文献（与同组其他编号并列），告警“在正文未找到对应引用标记、未建 CITES”的判定不成立（未建 CITES 系数字引用匹配遗漏）。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.63 review_item:P008_REV003（ref_entry_uncited）

```
对象=review_item:P008_REV003（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=References 第57条（Cheng 2023）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.57 条目“[57] Dawei Cheng, Yujia Ye, Sheng Xiang, Zhenwei Ma, Ying Zhang, and Changjun Jiang. Antimoney laundering by group-aware deep graph learning. IEEE Transactions on Knowledge and Data Engineering, 35(12):12444–12457, 2023.”（本篇 References 为连续数字编号 [1]–[573]，PDF p.53–88）；正文定位：PDF p.6 Table 1 “Outlier Detection” 行 References 列“[124, 57, 560]”（Table 1 图注“Summary of Task Applications and Exemplary Queries for GraphRAG in each domain.”，其 References 列逐任务列出所引文献编号）。核验结论=正文 p.6 Table 1 的 References 列确以数字 [57] 引用该文献（与同组其他编号并列），告警“在正文未找到对应引用标记、未建 CITES”的判定不成立（未建 CITES 系数字引用匹配遗漏）。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.64 review_item:P008_REV004（ref_entry_uncited）

```
对象=review_item:P008_REV004（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=References 第60条（Bioinformatics 2022）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.57 条目“[60] Yi Cheng and Xiuli Ma. scgac: a graph attentional architecture for clustering single-cell RNA-seq data. Bioinformatics, 38(8):2187–2193, 2022.”（本篇 References 为连续数字编号 [1]–[573]，PDF p.53–88）；正文定位：PDF p.6 Table 1 “Clustering” 行 References 列“[64, 502, 117, 60]”（Table 1 图注“Summary of Task Applications and Exemplary Queries for GraphRAG in each domain.”，其 References 列逐任务列出所引文献编号）。核验结论=正文 p.6 Table 1 的 References 列确以数字 [60] 引用该文献（与同组其他编号并列），告警“在正文未找到对应引用标记、未建 CITES”的判定不成立（未建 CITES 系数字引用匹配遗漏）。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.65 review_item:P008_REV005（ref_entry_uncited）

```
对象=review_item:P008_REV005（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=References 第64条（Bioinformatics 2022）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.57 条目“[64] Madalina Ciortan and Matthieu Defrance. Gnn-based embedding for clustering scrna-seq data. Bioinformatics, 38(4):1037–1044, 2022.”（本篇 References 为连续数字编号 [1]–[573]，PDF p.53–88）；正文定位：PDF p.6 Table 1 “Clustering” 行 References 列“[64, 502, 117, 60]”（Table 1 图注“Summary of Task Applications and Exemplary Queries for GraphRAG in each domain.”，其 References 列逐任务列出所引文献编号）。核验结论=正文 p.6 Table 1 的 References 列确以数字 [64] 引用该文献（与同组其他编号并列），告警“在正文未找到对应引用标记、未建 CITES”的判定不成立（未建 CITES 系数字引用匹配遗漏）。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.66 review_item:P008_REV006（ref_entry_uncited）

```
对象=review_item:P008_REV006（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=References 第91条（communications 2022）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.58 条目“[91] Kangning Dong and Shihua Zhang. Deciphering spatial domains from spatially resolved transcriptomics with an adaptive graph attention auto-encoder. Nature communications, 13(1):1739, 2022.”（本篇 References 为连续数字编号 [1]–[573]，PDF p.53–88）；正文定位：PDF p.6 Table 1 “Spatial Domain Identification” 行 References 列“[154, 91]”（Table 1 图注“Summary of Task Applications and Exemplary Queries for GraphRAG in each domain.”，其 References 列逐任务列出所引文献编号）。核验结论=正文 p.6 Table 1 的 References 列确以数字 [91] 引用该文献（与同组其他编号并列），告警“在正文未找到对应引用标记、未建 CITES”的判定不成立（未建 CITES 系数字引用匹配遗漏）。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.67 review_item:P008_REV007（ref_entry_uncited）

```
对象=review_item:P008_REV007（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=References 第117条（Gan 2022）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.60 条目“[117] Yanglan Gan, Xingyu Huang, Guobing Zou, Shuigeng Zhou, and Jihong Guan. Deep structural clustering for single-cell RNA-seq data jointly through autoencoder and graph neural network. Briefings in Bioinformatics, 23(2):bbac018, 2022.”（本篇 References 为连续数字编号 [1]–[573]，PDF p.53–88）；正文定位：PDF p.6 Table 1 “Clustering” 行 References 列“[64, 502, 117, 60]”（Table 1 图注“Summary of Task Applications and Exemplary Queries for GraphRAG in each domain.”，其 References 列逐任务列出所引文献编号）。核验结论=正文 p.6 Table 1 的 References 列确以数字 [117] 引用该文献（与同组其他编号并列），告警“在正文未找到对应引用标记、未建 CITES”的判定不成立（未建 CITES 系数字引用匹配遗漏）。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.68 review_item:P008_REV008（ref_entry_uncited）

```
对象=review_item:P008_REV008（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=References 第161条（arXiv 2008）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.63 条目“[161] Kexin Huang. scgnn: scrna-seq dropout imputation via induced hierarchical cell similarity graph. arXiv preprint arXiv:2008.03322, 2020.”（告警中的“2008”系 arXiv 编号 2008.03322 被误解析为年份，实际出版年 2020）（本篇 References 为连续数字编号 [1]–[573]，PDF p.53–88）；正文定位：PDF p.6 Table 1 “Gene Imputation” 行 References 列“[334, 161, 414, 469, 440]”（Table 1 图注“Summary of Task Applications and Exemplary Queries for GraphRAG in each domain.”，其 References 列逐任务列出所引文献编号）。核验结论=正文 p.6 Table 1 的 References 列确以数字 [161] 引用该文献（与同组其他编号并列），告警“在正文未找到对应引用标记、未建 CITES”的判定不成立（未建 CITES 系数字引用匹配遗漏）。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.69 review_item:P008_REV009（ref_entry_uncited）

```
对象=review_item:P008_REV009（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=References 第212条（Kong 2024）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.66 条目“[212] Lecheng Kong, Jiarui Feng, Hao Liu, Chengsong Huang, Jiaxin Huang, Yixin Chen, and Muhan Zhang. Gofa: A generative one-for-all model for joint graph language modeling. arXiv preprint arXiv:2407.09709, 2024.”（本篇 References 为连续数字编号 [1]–[573]，PDF p.53–88）；正文定位：PDF p.6 Table 1 “Text Generation” 行 References 列“[429, 49, 212]”（Table 1 图注“Summary of Task Applications and Exemplary Queries for GraphRAG in each domain.”，其 References 列逐任务列出所引文献编号）。核验结论=正文 p.6 Table 1 的 References 列确以数字 [212] 引用该文献（与同组其他编号并列），告警“在正文未找到对应引用标记、未建 CITES”的判定不成立（未建 CITES 系数字引用匹配遗漏）。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.70 review_item:P008_REV010（ref_entry_uncited）

```
对象=review_item:P008_REV010（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=References 第226条（Li 2024）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.67 条目“[226] Guanghua Li, Wensheng Lu, Wei Zhang, Defu Lian, Kezhong Lu, Rui Mao, Kai Shu, and Hao Liao. Re-search for the truth: Multi-round retrieval-augmented large language models are strong fake news detectors. arXiv preprint arXiv:2403.09747, 2024.”（本篇 References 为连续数字编号 [1]–[573]，PDF p.53–88）；正文定位：PDF p.6 Table 1 “Fake News Detection” 行 References 列“[331, 226]”（Table 1 图注“Summary of Task Applications and Exemplary Queries for GraphRAG in each domain.”，其 References 列逐任务列出所引文献编号）。核验结论=正文 p.6 Table 1 的 References 列确以数字 [226] 引用该文献（与同组其他编号并列），告警“在正文未找到对应引用标记、未建 CITES”的判定不成立（未建 CITES 系数字引用匹配遗漏）。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.71 review_item:P008_REV011（ref_entry_uncited）

```
对象=review_item:P008_REV011（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=References 第334条（Rao 2021）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.73 条目“[334] Jiahua Rao, Xiang Zhou, Yutong Lu, Huiying Zhao, and Yuedong Yang. Imputing single-cell RNA-seq data by combining graph convolution and autoencoder neural networks. iScience, 24(5), 2021.”（本篇 References 为连续数字编号 [1]–[573]，PDF p.53–88）；正文定位：PDF p.6 Table 1 “Gene Imputation” 行 References 列“[334, 161, 414, 469, 440]”（Table 1 图注“Summary of Task Applications and Exemplary Queries for GraphRAG in each domain.”，其 References 列逐任务列出所引文献编号）。核验结论=正文 p.6 Table 1 的 References 列确以数字 [334] 引用该文献（与同组其他编号并列），告警“在正文未找到对应引用标记、未建 CITES”的判定不成立（未建 CITES 系数字引用匹配遗漏）。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.72 review_item:P008_REV012（ref_entry_uncited）

```
对象=review_item:P008_REV012（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=References 第371条（bioinformatics 2021）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.75 条目“[371] Qianqian Song and Jing Su. Dstg: deconvoluting spatial transcriptomics data through graph-based artificial intelligence. Briefings in bioinformatics, 22(5):bbaa414, 2021.”（本篇 References 为连续数字编号 [1]–[573]，PDF p.53–88）；正文定位：PDF p.6 Table 1 “Cell Type Deconvolution” 行 References 列“[84, 371]”（Table 1 图注“Summary of Task Applications and Exemplary Queries for GraphRAG in each domain.”，其 References 列逐任务列出所引文献编号）。核验结论=正文 p.6 Table 1 的 References 列确以数字 [371] 引用该文献（与同组其他编号并列），告警“在正文未找到对应引用标记、未建 CITES”的判定不成立（未建 CITES 系数字引用匹配遗漏）。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.73 review_item:P008_REV013（ref_entry_uncited）

```
对象=review_item:P008_REV013（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=References 第440条（Wen 2022）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.80 条目“[440] Hongzhi Wen, Wei Jin, Jiayuan Ding, Christopher Xu, Yuying Xie, and Jiliang Tang. Bichannel masked graph autoencoders for spatially resolved single-cell transcriptomics data imputation. In NeurIPS 2022 AI for Science: Progress and Promises.”（本篇 References 为连续数字编号 [1]–[573]，PDF p.53–88）；正文定位：PDF p.6 Table 1 “Gene Imputation” 行 References 列“[334, 161, 414, 469, 440]”（Table 1 图注“Summary of Task Applications and Exemplary Queries for GraphRAG in each domain.”，其 References 列逐任务列出所引文献编号）。核验结论=正文 p.6 Table 1 的 References 列确以数字 [440] 引用该文献（与同组其他编号并列），告警“在正文未找到对应引用标记、未建 CITES”的判定不成立（未建 CITES 系数字引用匹配遗漏）。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.74 review_item:P008_REV014（ref_entry_uncited）

```
对象=review_item:P008_REV014（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=References 第469条（Xu 2021）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.81 条目“[469] Chenyang Xu, Lei Cai, and Jingyang Gao. An efficient scrna-seq dropout imputation method using graph attention network. BMC bioinformatics, 22:1–18, 2021.”（本篇 References 为连续数字编号 [1]–[573]，PDF p.53–88）；正文定位：PDF p.6 Table 1 “Gene Imputation” 行 References 列“[334, 161, 414, 469, 440]”（Table 1 图注“Summary of Task Applications and Exemplary Queries for GraphRAG in each domain.”，其 References 列逐任务列出所引文献编号）。核验结论=正文 p.6 Table 1 的 References 列确以数字 [469] 引用该文献（与同组其他编号并列），告警“在正文未找到对应引用标记、未建 CITES”的判定不成立（未建 CITES 系数字引用匹配遗漏）。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.75 review_item:P008_REV015（ref_entry_uncited）

```
对象=review_item:P008_REV015（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=References 第502条（Yu 2022）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.83 条目“[502] Zhuohan Yu, Yifu Lu, Yunhe Wang, Fan Tang, Ka-Chun Wong, and Xiangtao Li. Zinb-based graph embedding autoencoder for single-cell RNA-seq interpretations. In Proceedings of the AAAI conference on artificial intelligence, volume 36, pages 4671–4679, 2022.”（本篇 References 为连续数字编号 [1]–[573]，PDF p.53–88）；正文定位：PDF p.6 Table 1 “Clustering” 行 References 列“[64, 502, 117, 60]”（Table 1 图注“Summary of Task Applications and Exemplary Queries for GraphRAG in each domain.”，其 References 列逐任务列出所引文献编号）。核验结论=正文 p.6 Table 1 的 References 列确以数字 [502] 引用该文献（与同组其他编号并列），告警“在正文未找到对应引用标记、未建 CITES”的判定不成立（未建 CITES 系数字引用匹配遗漏）。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.76 review_item:P008_REV016（ref_entry_uncited）

```
对象=review_item:P008_REV016（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=References 第543条（Zhang 2021）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.86 条目“[543] Zhenyu Zhang, Bowen Yu, Xiaobo Shu, Xue Mengge, Tingwen Liu, and Li Guo. From what to why: Improving relation extraction with rationale graph. In Findings of the Association for Computational Linguistics: ACL-IJCNLP 2021, pages 86–95, 2021.”（本篇 References 为连续数字编号 [1]–[573]，PDF p.53–88）；正文定位：PDF p.6 Table 1 “Relational Extraction” 行 References 列“[409, 302, 344, 63, 558, 543]”（Table 1 图注“Summary of Task Applications and Exemplary Queries for GraphRAG in each domain.”，其 References 列逐任务列出所引文献编号）。核验结论=正文 p.6 Table 1 的 References 列确以数字 [543] 引用该文献（与同组其他编号并列），告警“在正文未找到对应引用标记、未建 CITES”的判定不成立（未建 CITES 系数字引用匹配遗漏）。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.77 review_item:P008_REV017（ref_entry_uncited）

```
对象=review_item:P008_REV017（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=References 第547条（Zhang 2023）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.86 条目“[547] Zixuan Zhang, Heba Elfardy, Markus Dreyer, Kevin Small, Heng Ji, and Mohit Bansal. Enhancing multi-document summarization with cross-document graph-based information extraction. In Proceedings of the 17th Conference of the European Chapter of the Association for Computational Linguistics, pages 1696–1707, 2023.”（本篇 References 为连续数字编号 [1]–[573]，PDF p.53–88）；正文定位：PDF p.6 Table 1 “Document Summarization” 行 References 列“[491, 408, 237, 519, 548, 462, 547, 482, 231, 45, 525, 98]”（Table 1 图注“Summary of Task Applications and Exemplary Queries for GraphRAG in each domain.”，其 References 列逐任务列出所引文献编号）。核验结论=正文 p.6 Table 1 的 References 列确以数字 [547] 引用该文献（与同组其他编号并列），告警“在正文未找到对应引用标记、未建 CITES”的判定不成立（未建 CITES 系数字引用匹配遗漏）。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.78 review_item:P008_REV018（ref_entry_uncited）

```
对象=review_item:P008_REV018（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=References 第548条（Zhao 2024）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.86 条目“[548] Chenlong Zhao, Xiwen Zhou, Xiaopeng Xie, and Yong Zhang. Hierarchical attention graph for scientific document summarization in global and local level. arXiv preprint arXiv:2405.10202, 2024.”（本篇 References 为连续数字编号 [1]–[573]，PDF p.53–88）；正文定位：PDF p.6 Table 1 “Document Summarization” 行 References 列“[491, 408, 237, 519, 548, 462, 547, 482, 231, 45, 525, 98]”（Table 1 图注“Summary of Task Applications and Exemplary Queries for GraphRAG in each domain.”，其 References 列逐任务列出所引文献编号）。核验结论=正文 p.6 Table 1 的 References 列确以数字 [548] 引用该文献（与同组其他编号并列），告警“在正文未找到对应引用标记、未建 CITES”的判定不成立（未建 CITES 系数字引用匹配遗漏）。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.79 review_item:P008_REV019（ref_entry_uncited）

```
对象=review_item:P008_REV019（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=References 第560条（Zhou 2023）在正文未找到对应引用标记，未建 CITES；References 定位：PDF p.87 条目“[560] Qihang Zhou, Jiming Chen, Haoyu Liu, Shibo He, and Wenchao Meng. Detecting multivariate time series anomalies with zero known label. In Proceedings of the AAAI Conference on Artificial Intelligence, volume 37, pages 4963–4971, 2023.”（本篇 References 为连续数字编号 [1]–[573]，PDF p.53–88）；正文定位：PDF p.6 Table 1 “Outlier Detection” 行 References 列“[124, 57, 560]”（Table 1 图注“Summary of Task Applications and Exemplary Queries for GraphRAG in each domain.”，其 References 列逐任务列出所引文献编号）。核验结论=正文 p.6 Table 1 的 References 列确以数字 [560] 引用该文献（与同组其他编号并列），告警“在正文未找到对应引用标记、未建 CITES”的判定不成立（未建 CITES 系数字引用匹配遗漏）。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.80 review_item:P008_REV020（numeric_no_ref）

```
对象=review_item:P008_REV020（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=正文数字引用 [143] 指向 [143]，但参考文献中没有该编号的条目；元数据 number=143、surface=[143]；正文定位：PDF p.37 原文“• MovieLens26 [416, 438, 510]: The MovieLens datasets describe people’s expressed preferences for movies [143].”；References 定位：PDF p.62 条目“[143] F Maxwell Harper and Joseph A Konstan. The movielens datasets: History and context. Acm transactions on interactive intelligent systems (tiis), 5(4):1–19, 2015.”（PDF p.53–88 的 References 为连续数字编号 [1]–[573]）。核验结论=正文确以数字 [143] 引用该文献，且 References 中存在编号 [143] 的对应条目，告警“参考文献中没有该编号的条目”不成立（shadow P008_CITED143 缺失/抽取解析遗漏了该条目，非 PDF 缺失）。处置=REJECTED + final_action=null。
```

### C.81 review_item:P008_REV021（numeric_no_ref）

```
对象=review_item:P008_REV021（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=正文数字引用 [186, 271, 428] 指向 [271]，但参考文献中没有该编号的条目；元数据 number=271、surface=[186, 271, 428]；正文定位：PDF p.2 §1 原文“…neighbors of Gene EZH2 following the relation [target], and find their intersected drug [186, 271, 428].”；p.10 亦见“[271, 347, 428, 134]”；References 定位：PDF p.69 条目“[271] LINHAO LUO, Yuan-Fang Li, Reza Haf, and Shirui Pan. Reasoning on graphs: Faithful and interpretable large language model reasoning. In The Twelfth International Conference on Learning Representations.”（PDF p.53–88 的 References 为连续数字编号 [1]–[573]）。核验结论=正文确以数字 [271] 引用该文献，且 References 中存在编号 [271] 的对应条目，告警“参考文献中没有该编号的条目”不成立（shadow P008_CITED271 缺失/抽取解析遗漏了该条目，非 PDF 缺失）。处置=REJECTED + final_action=null。
```

### C.82 review_item:P008_REV022（numeric_no_ref）

```
对象=review_item:P008_REV022（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=正文数字引用 [322] 指向 [322]，但参考文献中没有该编号的条目；元数据 number=322、surface=[322]；正文定位：PDF p.40 原文“…by the analogy between gravitational forces affecting celestial bodies and electrical forces between charged particles [322].”；References 定位：PDF p.72 条目“[322] Joseph Priestley. “The” History and Present State of Electricity: With Original Experiments. C. Bathurst and T. Lowndes, in Fleet-Street, J. Rivington and J. Johnson, in . . . , 1775.”（PDF p.53–88 的 References 为连续数字编号 [1]–[573]）。核验结论=正文确以数字 [322] 引用该文献，且 References 中存在编号 [322] 的对应条目，告警“参考文献中没有该编号的条目”不成立（shadow P008_CITED322 缺失/抽取解析遗漏了该条目，非 PDF 缺失）。处置=REJECTED + final_action=null。
```

### C.83 review_item:P008_REV023（numeric_no_ref）

```
对象=review_item:P008_REV023（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=正文数字引用 [381] 指向 [381]，但参考文献中没有该编号的条目；元数据 number=381、surface=[381]；正文定位：PDF p.13 原文“ToG [381] starts by identifying initial entities and then iteratively expands reasoning paths until enough information is gathered…”；p.19 亦见“[110, 381, 443, 530, 308, 493]”；References 定位：PDF p.76 条目“[381] Jiashuo Sun, Chengjin Xu, Lumingyuan Tang, Saizhuo Wang, Chen Lin, Yeyun Gong, Lionel Ni, Heung-Yeung Shum, and Jian Guo. Think-on-graph: Deep and responsible reasoning of large language model on knowledge graph. In The Twelfth International Conference on Learning Representations.”（PDF p.53–88 的 References 为连续数字编号 [1]–[573]）。核验结论=正文确以数字 [381] 引用该文献，且 References 中存在编号 [381] 的对应条目，告警“参考文献中没有该编号的条目”不成立（shadow P008_CITED381 缺失/抽取解析遗漏了该条目，非 PDF 缺失）。处置=REJECTED + final_action=null。
```

### C.84 review_item:P008_REV024（numeric_no_ref）

```
对象=review_item:P008_REV024（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=正文数字引用 [433] 指向 [433]，但参考文献中没有该编号的条目；元数据 number=433、surface=[433]；正文定位：PDF p.9 原文““Graph-in, Text-out” and “Graph-in, Graph-out” processes [433].”；p.17 §2.6.3 原文“RetMol [433] is particularly versatile because it can work with various encoder and decoder architectures…”；References 定位：PDF p.79 条目“[433] Zichao Wang, Weili Nie, Zhuoran Qiao, Chaowei Xiao, Richard Baraniuk, and Anima Anandkumar. Retrieval-based controllable molecule generation. In The Eleventh International Conference on Learning Representations.”（PDF p.53–88 的 References 为连续数字编号 [1]–[573]）。核验结论=正文确以数字 [433] 引用该文献，且 References 中存在编号 [433] 的对应条目，告警“参考文献中没有该编号的条目”不成立（shadow P008_CITED433 缺失/抽取解析遗漏了该条目，非 PDF 缺失）。处置=REJECTED + final_action=null。
```

### C.85 review_item:P008_REV025（numeric_no_ref）

```
对象=review_item:P008_REV025（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=正文数字引用 [447] 指向 [447]，但参考文献中没有该编号的条目；元数据 number=447、surface=[447]；正文定位：PDF p.8 §2.3.4 原文“Query decomposition [447] aims to split the input query into multiple distinct subqueries, which are used to first retrieve sub-results and aggregate…”；References 定位：PDF p.80 条目“[447] Eugene Wong and Karel Youssefi. Decomposition—a strategy for query processing. ACM Transactions on Database Systems (TODS), 1(3):223–241, 1976.”（PDF p.53–88 的 References 为连续数字编号 [1]–[573]）。核验结论=正文确以数字 [447] 引用该文献，且 References 中存在编号 [447] 的对应条目，告警“参考文献中没有该编号的条目”不成立（shadow P008_CITED447 缺失/抽取解析遗漏了该条目，非 PDF 缺失）。处置=REJECTED + final_action=null。
```

### C.86 review_item:P008_REV026（numeric_no_ref）

```
对象=review_item:P008_REV026（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=正文数字引用 [518, 461] 指向 [518]，但参考文献中没有该编号的条目；元数据 number=518、surface=[518, 461]；正文定位：PDF p.24 原文“…and by utilizing document-level relationships [518, 461].”；p.6 Table 1 的 References 列亦含“[538, 259, 518, 461]”；References 定位：PDF p.84 条目“[518] Haopeng Zhang and Jiawei Zhang. Text graph transformer for document classification. In Conference on empirical methods in natural language processing (EMNLP), 2020.”（PDF p.53–88 的 References 为连续数字编号 [1]–[573]）。核验结论=正文确以数字 [518] 引用该文献，且 References 中存在编号 [518] 的对应条目，告警“参考文献中没有该编号的条目”不成立（shadow P008_CITED518 缺失/抽取解析遗漏了该条目，非 PDF 缺失）。处置=REJECTED + final_action=null。
```

### C.87 review_item:P008_REV027（numeric_no_ref）

```
对象=review_item:P008_REV027（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=正文数字引用 [492, 493, 530, 185, 110] 指向 [530]，但参考文献中没有该编号的条目；元数据 number=530、surface=[492, 493, 530, 185, 110]；正文定位：PDF p.10 原文“…many methods extract all paths less than length l between the nodes identified by entity linking [492, 493, 530, 185, 110]…”；p.19 亦见“[110, 381, 443, 530, 308, 493]”；References 定位：PDF p.85 条目“[530] Xikun Zhang, Antoine Bosselut, Michihiro Yasunaga, Hongyu Ren, Percy Liang, Christopher D Manning, and Jure Leskovec. Greaselm: Graph reasoning enhanced language models. In International Conference on Learning Representations.”（PDF p.53–88 的 References 为连续数字编号 [1]–[573]）。核验结论=正文确以数字 [530] 引用该文献，且 References 中存在编号 [530] 的对应条目，告警“参考文献中没有该编号的条目”不成立（shadow P008_CITED530 缺失/抽取解析遗漏了该条目，非 PDF 缺失）。处置=REJECTED + final_action=null。
```

### C.88 review_item:P008_REV028（numeric_no_ref）

```
对象=review_item:P008_REV028（paper_id=P008；Zotero PDF《Han 等 - 2025 - Retrieval-Augmented Generation with Graphs (GraphRAG).pdf》）；告警=正文数字引用 [454, 569] 指向 [569]，但参考文献中没有该编号的条目；元数据 number=569、surface=[454, 569]；正文定位：PDF p.9 原文““Text-in, Graph-out” [454, 569]…”；p.38 亦见“For the planning graph [356, 569]…”；References 定位：PDF p.87 条目“[569] Yuchen Zhuang, Xiang Chen, Tong Yu, Saayan Mitra, Victor Bursztyn, Ryan A Rossi, Somdeb Sarkhel, and Chao Zhang. Toolchain*: Efficient action space navigation in large language models with a* search. In The Twelfth International Conference on Learning Representations.”（PDF p.53–88 的 References 为连续数字编号 [1]–[573]）。核验结论=正文确以数字 [569] 引用该文献，且 References 中存在编号 [569] 的对应条目，告警“参考文献中没有该编号的条目”不成立（shadow P008_CITED569 缺失/抽取解析遗漏了该条目，非 PDF 缺失）。处置=REJECTED + final_action=null。
```

### C.89 review_item:P009_REV002（ref_entry_uncited）

```
对象=review_item:P009_REV002（paper_id=P009；Zotero PDF《Izacard和Grave - 2021 - Leveraging Passage Retrieval with Generative Models for Open Domain Question Answering.pdf》，印刷页 874–880）；告警=References 第2条（Brown 2020）在正文未找到对应引用标记，未建 CITES；元数据 position=2、surname=Brown。References 定位：PDF p.5（印刷页 878）References 条目“Tom B Brown, Benjamin Mann, Nick Ryder, Melanie Subbiah, Jared Kaplan, Prafulla Dhariwal, Arvind Neelakantan, Pranav Shyam, Girish Sastry, Amanda Askell, et al. 2020. Language models are few-shot learners. arXiv preprint arXiv:2005.14165.”。正文定位：PDF p.3（印刷页 876）Table 1 行“GPT-3 few shot (Brown et al., 2020) 29.9 - 71.2 - -”，以作者-年份标记 (Brown et al., 2020) 显式引用该文献（表格即正文组成部分）。核验结论=References 条目在正文 Table 1 中存在对应引用标记，告警“在正文未找到对应引用标记、未建 CITES”不成立（未建 CITES 系表格内引用匹配遗漏）。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.90 review_item:P009_REV003（ref_entry_uncited）

```
对象=review_item:P009_REV003（paper_id=P009；Zotero PDF《Izacard和Grave - 2021 - Leveraging Passage Retrieval with Generative Models for Open Domain Question Answering.pdf》，印刷页 874–880）；告警=References 第12条（Kočiský 2018）在正文未找到对应引用标记，未建 CITES；元数据 position=12、surname=Kočiský。References 定位：PDF p.6（印刷页 879）References 条目“Tomáš Kočiský, Jonathan Schwarz, Phil Blunsom, Chris Dyer, Karl Moritz Hermann, Gábor Melis, and Edward Grefenstette. 2018. The NarrativeQA reading comprehension challenge. Transactions of the Association for Computational Linguistics, 6:317–328.”（本篇 References 为作者-年份字母序，无印刷编号，position=12 系抽取器内部序号）。正文定位：PDF p.2（印刷页 875）§2 Related work 原文“Generative question answering was mostly considered in previous work for datasets requiring to generate answers, such as NarrativeQA (Kočiský et al., 2018), CoQA (Reddy et al., 2019) or ELI5 (Fan et al., 2019).”，以作者-年份标记显式引用。核验结论=References 条目在正文有对应引用标记，告警“在正文未找到对应引用标记、未建 CITES”不成立（未建 CITES 系引用匹配遗漏）。处置=REJECTED + final_action=null：所告未引用不成立。
```

### C.91 review_item:P009_REV004（author_year_no_ref）

```
对象=review_item:P009_REV004（paper_id=P009；Zotero PDF《Izacard和Grave - 2021 - Leveraging Passage Retrieval with Generative Models for Open Domain Question Answering.pdf》，印刷页 874–880）；告警=正文引用 kočisky 2018 在参考文献中找不到对应条目；元数据 surname=kočisky、year=2018、suffix=null、candidates=[]。正文定位：PDF p.2（印刷页 875）§2 Related work 原文“such as NarrativeQA (Kočiský et al., 2018), CoQA (Reddy et al., 2019) or ELI5 (Fan et al., 2019)”，确为对 NarrativeQA 论文的作者-年份引用。References 定位：PDF p.6（印刷页 879）存在条目“Tomáš Kočiský, Jonathan Schwarz, Phil Blunsom, Chris Dyer, Karl Moritz Hermann, Gábor Melis, and Edward Grefenstette. 2018. The NarrativeQA reading comprehension challenge. Transactions of the Association for Computational Linguistics, 6:317–328.”（PDF 提取文本因字体呈现为“Kocˇisky`”）。核验结论=该 2018 年 Kočiský 条目在 References 中确实存在，告警“找不到对应条目”系告警侧 surname 归一化/变音符号（kočisky 小写无附加符号 vs Kočiský）与 PDF 提取字形差异导致的匹配遗漏，并非文献缺失。处置=REJECTED + final_action=null：所谓条目缺失不成立。
```

### C.92 review_item:P010_REV002（ref_entry_uncited）

```
对象=review_item:P010_REV002（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第1条（Bevilacqua 2022）在正文未找到对应引用标记，未建 CITES（metadata position=1、surname=Bevilacqua）；正文定位：PDF p22 §5.4 KILT Results 的 Table 10 行“SEAL (Bevilacqua et al., 2022)”；References 定位：PDF p35 条目“M. Bevilacqua, G. Ottaviano, P. Lewis, S. Yih, S. Riedel, and F. Petroni. Autoregressive search engines: Generating substrings as document identifiers. In NeurIPS, 2022.”（shadow P010_CITED001）；结论=正文以作者-年份引用 SEAL (Bevilacqua et al., 2022)，参考文献存在对应条目，引用关系成立；处置=REJECTED + final_action=null：所告“正文未找到对应引用标记/未建 CITES”不成立，该条被正文表格引用。
```

### C.93 review_item:P010_REV003（ref_entry_uncited）

```
对象=review_item:P010_REV003（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第5条（Cao 2021）在正文未找到对应引用标记，未建 CITES（metadata position=5、surname=Cao）；正文定位：PDF p22 §5.4 Table 10 行“GENRE (Cao et al., 2021)”；References 定位：PDF p36 条目“N. D. Cao, G. Izacard, S. Riedel, and F. Petroni. Autoregressive entity retrieval. In ICLR, 2021.”（shadow P010_CITED005）；结论=正文表格以作者-年份引用 GENRE (Cao et al., 2021)，参考文献条目存在，引用关系成立；处置=REJECTED + final_action=null：所告“未在正文找到引用标记/未建 CITES”不成立，该条被 Table 10 引用。
```

### C.94 review_item:P010_REV004（ref_entry_uncited）

```
对象=review_item:P010_REV004（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第9条（ACL 2018）在正文未找到对应引用标记，未建 CITES（metadata position=9、surname=ACL）；正文定位：PDF p10 §3.1.1 原文“In open-domain QA, models can extract a span of text from retrieved documents as the answer (Chen et al., 2017; Clark and Gardner, 2018; Wang et al., 2019; Karpukhin et al., 2020)”；References 定位：PDF p36 条目“C. Clark and M. Gardner. Simple and effective multi-paragraph reading comprehension. In ACL, 2018.”（shadow P010_CITED009）；结论=正文实际引用为 Clark and Gardner, 2018，参考文献条目存在；告警姓氏“ACL”系从 venue“In ACL, 2018”误取；处置=REJECTED + final_action=null：引用存在，告警为参考文献作者解析错误（venue 误当姓氏），不成立。
```

### C.95 review_item:P010_REV005（ref_entry_uncited）

```
对象=review_item:P010_REV005（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第16条（Fajcik 2021）在正文未找到对应引用标记，未建 CITES（metadata position=16、surname=Fajcik）；正文定位：PDF p21 Table 8 行“R2-D2 (Fajcik et al., 2021)”；References 定位：PDF p37 条目“M. Fajcik, M. Docekal, K. Ondrej, and P. Smrz. R2-D2: A modular baseline for open-domain question answering. In Findings of EMNLP, 2021.”（shadow P010_CITED016）；结论=正文表格以作者-年份引用 R2-D2 (Fajcik et al., 2021)，参考文献条目存在，引用关系成立；处置=REJECTED + final_action=null：所告“未在正文找到引用标记/未建 CITES”不成立，该条被 Table 8 引用。
```

### C.96 review_item:P010_REV006（ref_entry_uncited）

```
对象=review_item:P010_REV006（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第17条（NIPS 2005）在正文未找到对应引用标记，未建 CITES（metadata position=17、surname=NIPS）；正文定位：PDF p12 §3.2 Few-shot Learning 原文“Few-shot learning, the task of learning from very few examples, has been studied for decades (Thrun and Pratt, 1998; Fink, 2005; Vinyals et al., 2016)”；References 定位：PDF p37 条目“M. Fink. Object classification from a single example utilizing class relevance metrics. In NIPS, 2005.”（shadow P010_CITED017）；结论=正文实际引用为 Fink, 2005，参考文献条目存在；告警姓氏“NIPS”系从 venue“In NIPS, 2005”误取；处置=REJECTED + final_action=null：引用存在，告警为 venue 误当作者姓氏的解析错误，不成立。
```

### C.97 review_item:P010_REV007（ref_entry_uncited）

```
对象=review_item:P010_REV007（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第19条（Glass 2022）在正文未找到对应引用标记，未建 CITES（metadata position=19、surname=Glass）；正文定位：PDF p22 §5.4 Table 10 行“Re2G (Glass et al., 2022)”；References 定位：PDF p37 条目“M. Glass, G. Rossiello, M. F. M. Chowdhury, A. R. Naik, P. Cai, and A. Gliozzo. Re2g: Retrieve, rerank, generate, 2022.”（shadow P010_CITED019）；结论=正文表格以作者-年份引用 Re2G (Glass et al., 2022)，参考文献条目存在，引用关系成立；处置=REJECTED + final_action=null：所告“未在正文找到引用标记/未建 CITES”不成立，该条被 Table 10 引用。
```

### C.98 review_item:P010_REV008（ref_entry_uncited）

```
对象=review_item:P010_REV008（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第22条（Guu 2002）在正文未找到对应引用标记，未建 CITES（metadata position=22、surname=Guu）；正文定位：PDF p10 §2.4.3 原文“Finally, the last strategy is to decouple the encoding of the queries and documents as done in Guu et al. (2020).”；p11 原文“Guu et al. (2020) also explore a query-side finetuning at finetuning time to avoid index refreshes”；References 定位：PDF p37 条目“K. Guu, K. Lee, Z. Tung, P. Pasupat, and M.-W. Chang. Realm: Retrieval-augmented language model pre-training. arXiv:2002.08909, 2020.”（shadow P010_CITED022）；结论=正文以 Guu et al. (2020) 引用，参考文献条目年份为 2020；告警“Guu 2002”系把 arXiv 编号 2002.08909 误作年份；处置=REJECTED + final_action=null：引用存在，告警源于参考条目年份抽取错误（arXiv 编号误作年份），不成立。
```

### C.99 review_item:P010_REV009（ref_entry_uncited）

```
对象=review_item:P010_REV009（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第29条（EACL 2021a）在正文未找到对应引用标记，未建 CITES（metadata position=29、surname=EACL）；正文定位：PDF p4 §2.1.2 原文“We rely on the Fusion-in-Decoder modification of sequence-to-sequence models, and process each document independently in the encoder (Izacard and Grave, 2021a)”；p5 §2.2.1 原文“First, let us briefly review the Fusion-in-Decoder model (FiD, Izacard and Grave, 2021a)”；p21 Table 8 行“FiD (Izacard and Grave, 2021a)”；References 定位：PDF p38 条目“G. Izacard and E. Grave. Leveraging passage retrieval with generative models for open domain question answering. In EACL, 2021a.”（shadow P010_CITED029）；结论=正文实际引用为 Izacard and Grave, 2021a；告警姓氏“EACL”系从 venue 误取；处置=REJECTED + final_action=null：引用存在，告警为 venue 误当作者姓氏的解析错误，不成立。
```

### C.100 review_item:P010_REV010（ref_entry_uncited）

```
对象=review_item:P010_REV010（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第30条（ICLR 2021b）在正文未找到对应引用标记，未建 CITES（metadata position=30、surname=ICLR）；正文定位：PDF p5 §2.2.1 原文“The first loss that we consider is based on the attention scores of the language model, and is heavily inspired by Izacard and Grave (2021b)”；p7 §2.2.3 原文“(Izacard and Grave, 2021b; Sachan et al., 2021)”；p21 Table 8 行“FiD-KD (Izacard and Grave, 2021b)”；References 定位：PDF p38 条目“G. Izacard and E. Grave. Distilling knowledge from reader to retriever for question answering. In ICLR, 2021b.”（shadow P010_CITED030）；结论=正文实际引用为 Izacard and Grave, 2021b；告警姓氏“ICLR”系从 venue 误取；处置=REJECTED + final_action=null：引用存在，告警为 venue 误当作者姓氏的解析错误，不成立。
```

### C.101 review_item:P010_REV011（ref_entry_uncited）

```
对象=review_item:P010_REV011（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第33条（Jegou 2010）在正文未找到对应引用标记，未建 CITES（metadata position=33、surname=Jegou）；正文定位：PDF p27 §6.2.1 Index Compression 原文“we explore the effect of Product Quantization (PQ, Jegou et al., 2010), a popular lossy compression technique on Atlas-3B’s accuracy”；References 定位：PDF p38 条目“H. Jegou, M. Douze, and C. Schmid. Product quantization for nearest neighbor search. IEEE TPAMI, 2010.”（shadow P010_CITED033）；结论=正文以 (PQ, Jegou et al., 2010) 引用，参考文献条目存在，引用关系成立；处置=REJECTED + final_action=null：所告“未在正文找到引用标记/未建 CITES”不成立，该条被 §6.2.1 引用。
```

### C.102 review_item:P010_REV012（ref_entry_uncited）

```
对象=review_item:P010_REV012（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第35条（documentation 1972）在正文未找到对应引用标记，未建 CITES（metadata position=35、surname=documentation）；正文定位：PDF p10 §3.1.1 原文“Historically, this information retrieval step was implemented using term-matching methods, such as TF-IDF or BM25 (Jones, 1972; Robertson et al., 1995)”；References 定位：PDF p38 条目“K. S. Jones. A statistical interpretation of term specificity and its application in retrieval. Journal of documentation, 1972.”（shadow P010_CITED035）；结论=正文实际引用为 Jones, 1972，参考文献条目存在；告警姓氏“documentation”系从期刊名“Journal of documentation”误取；处置=REJECTED + final_action=null：引用存在，告警为期刊名误当作者姓氏的解析错误，不成立。
```

### C.103 review_item:P010_REV013（ref_entry_uncited）

```
对象=review_item:P010_REV013（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第38条（Karpukhin 2004）在正文未找到对应引用标记，未建 CITES（metadata position=38、surname=Karpukhin）；正文定位：PDF p4 §2.1.1 原文“where the query and documents are embedded independently by a transformer encoder (Huang et al., 2013; Karpukhin et al., 2020)”；p10 §3.1.1 原文“Popular supervised retrievers include DPR (Karpukhin et al., 2020)”；References 定位：PDF p39 条目“V. Karpukhin, B. Oğuz, S. Min, L. Wu, S. Edunov, D. Chen, and W.-t. Yih. Dense passage retrieval for open-domain question answering. arXiv:2004.04906, 2020.”（shadow P010_CITED038）；结论=正文以 Karpukhin et al., 2020 引用，参考条目年份为 2020；告警“Karpukhin 2004”系把 arXiv 编号 2004.04906 误作年份；处置=REJECTED + final_action=null：引用存在，告警源于参考条目年份抽取错误（arXiv 编号误作年份），不成立。
```

### C.104 review_item:P010_REV014（ref_entry_uncited）

```
对象=review_item:P010_REV014（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第41条（Krishna 2022）在正文未找到对应引用标记，未建 CITES（metadata position=41、surname=Krishna）；正文定位：PDF p22 Table 9 行“ProoFVer (Krishna et al., 2022)”；References 定位：PDF p39 条目“A. Krishna, S. Riedel, and A. Vlachos. ProoFVer: Natural logic theorem proving for fact verification. TACL, 2022.”（shadow P010_CITED041）；结论=正文表格以作者-年份引用 ProoFVer (Krishna et al., 2022)，参考文献条目存在，引用关系成立；处置=REJECTED + final_action=null：所告“未在正文找到引用标记/未建 CITES”不成立，该条被 Table 9 引用。
```

### C.105 review_item:P010_REV015（ref_entry_uncited）

```
对象=review_item:P010_REV015（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第45条（NAACL-HLT 2021）在正文未找到对应引用标记，未建 CITES（metadata position=45、surname=NAACL-HLT）；正文定位：PDF p12 §3.2 原文“Due to its simplicity, in this work we either employ simple prompts or simply feed in inputs without preprocessing, and perform full-model finetuning, a method similar to Le Scao and Rush (2021).”；References 定位：PDF p39 条目“T. Le Scao and A. Rush. How many data points is a prompt worth? In NAACL-HLT, 2021.”（shadow P010_CITED045）；结论=正文实际引用为 Le Scao and Rush (2021)，参考文献条目存在；告警姓氏“NAACL-HLT”系从 venue 误取；处置=REJECTED + final_action=null：引用存在，告警为 venue 误当作者姓氏的解析错误，不成立。
```

### C.106 review_item:P010_REV016（ref_entry_uncited）

```
对象=review_item:P010_REV016（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第52条（ACL-IJCNLP 2021）在正文未找到对应引用标记，未建 CITES（metadata position=52、surname=ACL-IJCNLP）；正文定位：PDF p12 §3.2 原文“or learning ‘soft-prompts’ (Lester et al., 2021; Li and Liang, 2021)”；References 定位：PDF p40 条目“X. L. Li and P. Liang. Prefix-tuning: Optimizing continuous prompts for generation. In ACL-IJCNLP, 2021.”（shadow P010_CITED052）；结论=正文实际引用为 Li and Liang, 2021，参考文献条目存在；告警姓氏“ACL-IJCNLP”系从 venue 误取；处置=REJECTED + final_action=null：引用存在，告警为 venue 误当作者姓氏的解析错误，不成立。
```

### C.107 review_item:P010_REV017（ref_entry_uncited）

```
对象=review_item:P010_REV017（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第59条（Petroni 2005）在正文未找到对应引用标记，未建 CITES（metadata position=59、surname=Petroni）；正文定位：PDF p13 §4.1.1 Knowledge-Intensive Language Tasks (KILT) 原文“First, we use the KILT evaluation suite (Petroni et al., 2020), containing 11 data sets corresponding to 5 tasks: fact checking, question answering, dialog generation, entity linking and slot-filling.”；References 定位：PDF p40 条目“F. Petroni, P. Lewis, A. Piktus, T. Rocktäschel, Y. Wu, A. H. Miller, and S. Riedel. How context affects language models’ factual predictions. arXiv:2005.04611, 2020.”（shadow P010_CITED059，canonical_name=How context affects language models' factual predictions）；结论=该参考条目实际年份为 2020，告警“Petroni 2005”系把 arXiv 编号 2005.04611 误作年份；正文 p13 存在 (Petroni et al., 2020) 引用标记，且参考文献中唯一 Petroni 2020 条目即本条（列表无独立 KILT 条目；正文将 Petroni et al., 2020 用于 KILT 评测套件，属论文自身引文标注瑕疵，但不改变作者-年份对应）；处置=REJECTED + final_action=null：作者-年份对应存在，告警源于参考条目年份抽取错误（arXiv 编号误作年份）导致未建 CITES，不成立。
```

### C.108 review_item:P010_REV018（ref_entry_uncited）

```
对象=review_item:P010_REV018（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第61条（Piktus 2021）在正文未找到对应引用标记，未建 CITES（metadata position=61、surname=Piktus）；正文定位：PDF p22 §5.4 Table 10 行“Sphere (Piktus et al., 2021)”；References 定位：PDF p40 条目“A. Piktus, F. Petroni, V. Karpukhin, D. Okhonko, S. Broscheit, G. Izacard, P. Lewis, B. Oğuz, E. Grave, W.-t. Yih, and S. Riedel. The web is your oyster - knowledge-intensive nlp against a very large web corpus, 2021.”（shadow P010_CITED061）；结论=正文表格以作者-年份引用 Sphere (Piktus et al., 2021)，参考文献条目存在，引用关系成立；处置=REJECTED + final_action=null：所告“未在正文找到引用标记/未建 CITES”不成立，该条被 Table 10 引用。
```

### C.109 review_item:P010_REV019（ref_entry_uncited）

```
对象=review_item:P010_REV019（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第64条（Lazaridou 2021）在正文未找到对应引用标记，未建 CITES（metadata position=64、surname=Lazaridou）；正文定位：PDF p12 §3 原文“leading to the further development of large models (Lieber et al., 2021; Rae et al., 2021; Smith et al., 2022; Chowdhery et al., 2022; Smith et al., 2022)”；p14 §4.2.3 原文“We perform additional document filtering, in a similar fashion to Gopher (Rae et al., 2021).”；p21 Table 7/8 与 p22 Table 9 多处“Gopher (Rae et al., 2021)”；References 定位：PDF p40 底–p41 顶跨页条目“J. W. Rae, S. Borgeaud, T. Cai, ... [续页] A. Lazaridou, A. Mensch, J.-B. Lespiau, ... G. Irving. Scaling language models: Methods, analysis & insights from training gopher, 2021.”（shadow P010_CITED064，canonical_name=Scaling language models: Methods, analysis & insights from training gopher, 2021）；结论=该条目即 Gopher 论文，第一作者为 J. W. Rae，正文以 (Rae et al., 2021) 多次引用，引用关系成立；参考文献抽取把 p41 续行首作者“A. Lazaridou, A. Mensch, ...”误作条目起始作者，导致姓氏解析为 Lazaridou 而未与 Rae 2021 匹配；处置=REJECTED + final_action=null：所告“未在正文找到引用标记/未建 CITES”不成立（条目实际被引；作者串跨页抽取异常见备注，供后续修正参考文献作者元数据）。
```

### C.110 review_item:P010_REV020（ref_entry_uncited）

```
对象=review_item:P010_REV020（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第68条（EMNLP 2013）在正文未找到对应引用标记，未建 CITES（metadata position=68、surname=EMNLP）；正文定位：PDF p10 §3.1.1 原文“a method inspired by reading comprehension (Richardson, 2013; Rajpurkar et al., 2016)”；p13 原文“namely MCTest (Richardson et al., 2013), RACE (Lai et al., 2017), ARC (Clark et al., 2018) and OBQA (Mihaylov et al., 2018)”；References 定位：PDF p41 条目“M. Richardson. MCTest: A Challenge Dataset for the Open-Domain Machine Comprehension of Text. In EMNLP, 2013.”（shadow P010_CITED068；该条为单作者 M. Richardson）；结论=正文实际引用为 Richardson, 2013（及 Richardson et al., 2013），参考文献条目存在；告警姓氏“EMNLP”系从 venue 误取；处置=REJECTED + final_action=null：引用存在，告警为 venue 误当作者姓氏的解析错误，不成立。
```

### C.111 review_item:P010_REV021（ref_entry_uncited）

```
对象=review_item:P010_REV021（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第72条（learners 2021）在正文未找到对应引用标记，未建 CITES（metadata position=72、surname=learners）；正文定位：PDF p12 §3.2 原文“for classification (Schick and Schütze, 2021a; Schick and Schutze, 2021; Gao et al., 2021; Tam et al., 2021)”；References 定位：PDF p41 条目“T. Schick and H. Schutze. It’s not just size that matters: Small language models are also few-shot learners, 2021.”（shadow P010_CITED072）；结论=正文以 Schick and Schutze, 2021 引用（无后缀 2021 版本），参考文献条目存在；告警姓氏“learners”系从标题末词误取；处置=REJECTED + final_action=null：引用存在，告警为标题词误当作者姓氏的解析错误，不成立。
```

### C.112 review_item:P010_REV022（ref_entry_uncited）

```
对象=review_item:P010_REV022（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第73条（EACL 2021a）在正文未找到对应引用标记，未建 CITES（metadata position=73、surname=EACL）；正文定位：PDF p12 §3.2 原文“for classification (Schick and Schütze, 2021a; Schick and Schutze, 2021; Gao et al., 2021; Tam et al., 2021)”；References 定位：PDF p41 条目“T. Schick and H. Schütze. Exploiting cloze-questions for few-shot text classification and natural language inference. In EACL, 2021a.”（shadow P010_CITED073）；结论=正文实际引用为 Schick and Schütze, 2021a，参考文献条目存在；告警姓氏“EACL”系从 venue 误取；处置=REJECTED + final_action=null：引用存在，告警为 venue 误当作者姓氏的解析错误，不成立。
```

### C.113 review_item:P010_REV023（ref_entry_uncited）

```
对象=review_item:P010_REV023（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第74条（EMNLP 2021b）在正文未找到对应引用标记，未建 CITES（metadata position=74、surname=EMNLP）；正文定位：PDF p12 §3.2 原文“or generation (Schick and Schütze, 2021b)”；References 定位：PDF p41 条目“T. Schick and H. Schütze. Few-shot text generation with natural language instructions. In EMNLP, 2021b.”（shadow P010_CITED074）；结论=正文实际引用为 Schick and Schütze, 2021b，参考文献条目存在；告警姓氏“EMNLP”系从 venue 误取；处置=REJECTED + final_action=null：引用存在，告警为 venue 误当作者姓氏的解析错误，不成立。
```

### C.114 review_item:P010_REV024（ref_entry_uncited）

```
对象=review_item:P010_REV024（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第83条（Overview 1998）在正文未找到对应引用标记，未建 CITES（metadata position=83、surname=Overview）；正文定位：PDF p12 §3.2 原文“has been studied for decades (Thrun and Pratt, 1998; Fink, 2005; Vinyals et al., 2016)”；References 定位：PDF p42 条目“S. Thrun and L. Pratt. Learning to Learn: Introduction and Overview, page 3–17. Kluwer Academic Publishers, USA, 1998. ISBN 0792380479.”（shadow P010_CITED083，canonical_name 被误取为 ISBN 0792380479）；结论=正文实际引用为 Thrun and Pratt, 1998，参考文献条目存在；告警姓氏“Overview”系从标题“Learning to Learn: Introduction and Overview”误取；处置=REJECTED + final_action=null：引用存在，告警为标题词误当作者姓氏的解析错误，不成立（shadow canonical_name 亦误取 ISBN，供后续修正）。
```

### C.115 review_item:P010_REV025（ref_entry_uncited）

```
对象=review_item:P010_REV025（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=References 第85条（LREC 1999）在正文未找到对应引用标记，未建 CITES（metadata position=85、surname=LREC）；正文定位：PDF p10 §3.1.1 原文“Previous work has shown that retrieval improves performance across a variety of tasks such as question answering (Voorhees, 1999; Chen et al., 2017; Kwiatkowski et al., 2019)”及“For open-domain question answering (Voorhees, 1999), documents are often retrieved from Wikipedia (Chen et al., 2017).”；References 定位：PDF p42 条目“E. M. Voorhees. The TREC-8 question answering track report. In LREC, 1999.”（shadow P010_CITED085）；结论=正文实际引用为 Voorhees, 1999，参考文献条目存在；告警姓氏“LREC”系从 venue 误取；处置=REJECTED + final_action=null：引用存在，告警为 venue 误当作者姓氏的解析错误，不成立。
```

### C.116 review_item:P010_REV026（author_year_no_ref）

```
对象=review_item:P010_REV026（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=正文引用 rae 2021 在参考文献中找不到对应条目（metadata surname=rae、year=2021、suffix=null、candidates=[]）；正文定位：PDF p1 §1 Introduction 原文“Large language models (LLMs) are impressive few-shot learners (Brown et al., 2020; Rae et al., 2021; Hoffmann et al., 2022; Chowdhery et al., 2022).”；p12 §3、p14 §4.2.3、p21 Table 7/8、p22 Table 9 另有“(Rae et al., 2021)”/“Gopher (Rae et al., 2021)”多处；References 定位：PDF p40 底–p41 顶条目“J. W. Rae, S. Borgeaud, T. Cai, ... [续页] A. Lazaridou, A. Mensch, ... G. Irving. Scaling language models: Methods, analysis & insights from training gopher, 2021.”（shadow P010_CITED064）；结论=存在对应参考文献条目（Gopher，第一作者 J. W. Rae），正文以 Rae et al., 2021 引用；告警因作者串跨页抽取从“A. Lazaridou”续行开始，Rae 未被识别为作者且无 alias/candidates；处置=REJECTED + final_action=null：参考文献条目存在，告警系作者串跨页抽取错误导致匹配失败，非“缺对应条目”，不成立。
```

### C.117 review_item:P010_REV027（author_year_no_ref）

```
对象=review_item:P010_REV027（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=正文引用 guu 2020 在参考文献中找不到对应条目（metadata surname=guu、year=2020、suffix=null、candidates=[]）；正文定位：PDF p2 §1 原文“(Guu et al., 2020; Lewis et al., 2020; Yogatama et al., 2021; Borgeaud et al., 2021, inter alia)”；p10 §2.4.3 原文“as done in Guu et al. (2020)”；p11 原文“Guu et al. (2020) also explore a query-side finetuning”；References 定位：PDF p37 条目“K. Guu, K. Lee, Z. Tung, P. Pasupat, and M.-W. Chang. Realm: Retrieval-augmented language model pre-training. arXiv:2002.08909, 2020.”（shadow P010_CITED022）；结论=参考文献条目存在（REALM，Guu et al., 2020），正文作者-年份引用对应；处置=REJECTED + final_action=null：所告“在参考文献中找不到对应条目”不成立，引用与条目均存在。
```

### C.118 review_item:P010_REV028（author_year_no_ref）

```
对象=review_item:P010_REV028（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=正文引用 izacard 2021（suffix=a）在参考文献中找不到对应条目（metadata surname=izacard、year=2021、suffix=a、candidates=[]）；正文定位：PDF p4 §2.1.2 原文“(Izacard and Grave, 2021a)”；p5 §2.2.1 原文“(FiD, Izacard and Grave, 2021a)”；p10 §3.1.1 原文“(Lewis et al., 2020; Izacard and Grave, 2021a; Min et al., 2020)”；p21 Table 8 行“FiD (Izacard and Grave, 2021a)”；References 定位：PDF p38 条目“G. Izacard and E. Grave. Leveraging passage retrieval with generative models for open domain question answering. In EACL, 2021a.”（shadow P010_CITED029，另见 REV009：该条 surname 被误解析为 venue“EACL”）；结论=参考文献条目存在（EACL 2021a），正文 (Izacard and Grave, 2021a) 对应；告警源于该参考条目作者解析错误（surname=EACL）致匹配失败；处置=REJECTED + final_action=null：所告“找不到对应条目”不成立，条目存在且被正文引用。
```

### C.119 review_item:P010_REV029（author_year_no_ref）

```
对象=review_item:P010_REV029（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=正文引用 karpukhin 2020 在参考文献中找不到对应条目（metadata surname=karpukhin、year=2020、suffix=null、candidates=[]）；正文定位：PDF p4 §2.1.1 原文“(Huang et al., 2013; Karpukhin et al., 2020)”；p10 §3.1.1 原文“Popular supervised retrievers include DPR (Karpukhin et al., 2020)”；References 定位：PDF p39 条目“V. Karpukhin, B. Oğuz, S. Min, L. Wu, S. Edunov, D. Chen, and W.-t. Yih. Dense passage retrieval for open-domain question answering. arXiv:2004.04906, 2020.”（shadow P010_CITED038，另见 REV013：年份被误取为 2004）；结论=参考文献条目存在（DPR，2020），正文 (Karpukhin et al., 2020) 对应；告警源于该条年份抽取错误（arXiv 编号 2004.04906 误作 2004）；处置=REJECTED + final_action=null：所告“找不到对应条目”不成立，条目存在且被正文引用。
```

### C.120 review_item:P010_REV030（author_year_no_ref）

```
对象=review_item:P010_REV030（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=正文引用 izacard 2021（suffix=b）在参考文献中找不到对应条目（metadata surname=izacard、year=2021、suffix=b、candidates=[]）；正文定位：PDF p5 §2.2.1 原文“heavily inspired by Izacard and Grave (2021b)”；p7 §2.2.3 原文“(Izacard and Grave, 2021b; Sachan et al., 2021)”；p21 Table 8 行“FiD-KD (Izacard and Grave, 2021b)”；References 定位：PDF p38 条目“G. Izacard and E. Grave. Distilling knowledge from reader to retriever for question answering. In ICLR, 2021b.”（shadow P010_CITED030，另见 REV010：该条 surname 被误解析为 venue“ICLR”）；结论=参考文献条目存在（ICLR 2021b），正文 (Izacard and Grave, 2021b) 对应；告警源于该参考条目作者解析错误（surname=ICLR）致匹配失败；处置=REJECTED + final_action=null：所告“找不到对应条目”不成立，条目存在且被正文引用。
```

### C.121 review_item:P010_REV031（author_year_no_ref）

```
对象=review_item:P010_REV031（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=正文引用 fid 2021（suffix=a）在参考文献中找不到对应条目（metadata surname=fid、year=2021、suffix=a、candidates=[]）；正文定位：PDF p5 §2.2.1 原文“First, let us briefly review the Fusion-in-Decoder model (FiD, Izacard and Grave, 2021a).”；p21 Table 8 行“FiD (Izacard and Grave, 2021a)”；p4 §2.1.2 原文“(Izacard and Grave, 2021a)”；References 定位：PDF p38 条目“G. Izacard and E. Grave. Leveraging passage retrieval with generative models for open domain question answering. In EACL, 2021a.”（shadow P010_CITED029）；结论=括号内 FiD 是模型名 Fusion-in-Decoder 的缩写，实际作者-年份引用为 Izacard and Grave, 2021a，对应参考文献条目存在；自动解析把模型缩写误作作者姓氏；处置=REJECTED + final_action=null：不存在缺失的 fid 2021a 条目，告警系模型缩写误识别为引用作者，不成立。
```

### C.122 review_item:P010_REV032（author_year_no_ref）

```
对象=review_item:P010_REV032（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=正文引用 voorhees 1999 在参考文献中找不到对应条目（metadata surname=voorhees、year=1999、suffix=null、candidates=[]）；正文定位：PDF p10 §3.1.1 原文“(Voorhees, 1999; Chen et al., 2017; Kwiatkowski et al., 2019)”及“For open-domain question answering (Voorhees, 1999)”；References 定位：PDF p42 条目“E. M. Voorhees. The TREC-8 question answering track report. In LREC, 1999.”（shadow P010_CITED085，另见 REV025：该条 surname 被误解析为 venue“LREC”）；结论=参考文献条目存在（Voorhees, 1999），正文引用对应；告警源于该参考条目作者解析错误（surname=LREC）致匹配失败；处置=REJECTED + final_action=null：所告“找不到对应条目”不成立，条目存在且被正文引用。
```

### C.123 review_item:P010_REV033（author_year_no_ref）

```
对象=review_item:P010_REV033（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=正文引用 jones 1972 在参考文献中找不到对应条目（metadata surname=jones、year=1972、suffix=null、candidates=[]）；正文定位：PDF p10 §3.1.1 原文“Historically, this information retrieval step was implemented using term-matching methods, such as TF-IDF or BM25 (Jones, 1972; Robertson et al., 1995).”；References 定位：PDF p38 条目“K. S. Jones. A statistical interpretation of term specificity and its application in retrieval. Journal of documentation, 1972.”（shadow P010_CITED035，另见 REV012：surname 被误解析为“documentation”）；结论=参考文献条目存在（Jones, 1972），正文引用对应；告警源于该参考条目作者解析错误（surname=documentation）致匹配失败；处置=REJECTED + final_action=null：所告“找不到对应条目”不成立，条目存在且被正文引用。
```

### C.124 review_item:P010_REV034（author_year_no_ref）

```
对象=review_item:P010_REV034（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=正文引用 thrun 1998 在参考文献中找不到对应条目（metadata surname=thrun、year=1998、suffix=null、candidates=[]）；正文定位：PDF p12 §3.2 原文“Few-shot learning, the task of learning from very few examples, has been studied for decades (Thrun and Pratt, 1998; Fink, 2005; Vinyals et al., 2016)”；References 定位：PDF p42 条目“S. Thrun and L. Pratt. Learning to Learn: Introduction and Overview, page 3–17. Kluwer Academic Publishers, USA, 1998. ISBN 0792380479.”（shadow P010_CITED083，另见 REV024：surname 被误解析为标题词“Overview”、canonical_name 误取 ISBN）；结论=参考文献条目存在（Thrun and Pratt, 1998），正文引用对应；告警源于该参考条目作者解析错误（surname=Overview）致匹配失败；处置=REJECTED + final_action=null：所告“找不到对应条目”不成立，条目存在且被正文引用。
```

### C.125 review_item:P010_REV035（author_year_no_ref）

```
对象=review_item:P010_REV035（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=正文引用 fink 2005 在参考文献中找不到对应条目（metadata surname=fink、year=2005、suffix=null、candidates=[]）；正文定位：PDF p12 §3.2 原文“Few-shot learning, the task of learning from very few examples, has been studied for decades (Thrun and Pratt, 1998; Fink, 2005; Vinyals et al., 2016)”；References 定位：PDF p37 条目“M. Fink. Object classification from a single example utilizing class relevance metrics. In NIPS, 2005.”（shadow P010_CITED017，另见 REV006：surname 被误解析为 venue“NIPS”）；结论=参考文献条目存在（Fink, 2005），正文引用对应；告警源于该参考条目作者解析错误（surname=NIPS）致匹配失败；处置=REJECTED + final_action=null：所告“找不到对应条目”不成立，条目存在且被正文引用。
```

### C.126 review_item:P010_REV036（author_year_no_ref）

```
对象=review_item:P010_REV036（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=正文引用 schick 2021（suffix=a）在参考文献中找不到对应条目（metadata surname=schick、year=2021、suffix=a、candidates=[]）；正文定位：PDF p12 §3.2 原文“for classification (Schick and Schütze, 2021a; Schick and Schutze, 2021; Gao et al., 2021; Tam et al., 2021)”；References 定位：PDF p41 条目“T. Schick and H. Schütze. Exploiting cloze-questions for few-shot text classification and natural language inference. In EACL, 2021a.”（shadow P010_CITED073，另见 REV022：surname 被误解析为 venue“EACL”）；结论=参考文献条目存在（EACL 2021a），正文 (Schick and Schütze, 2021a) 对应；告警源于该参考条目作者解析错误（surname=EACL）致匹配失败；处置=REJECTED + final_action=null：所告“找不到对应条目”不成立，条目存在且被正文引用。
```

### C.127 review_item:P010_REV037（author_year_no_ref）

```
对象=review_item:P010_REV037（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=正文引用 schick 2021（suffix=null）在参考文献中找不到对应条目（metadata surname=schick、year=2021、suffix=null、candidates=[]）；正文定位：PDF p12 §3.2 原文“for classification (Schick and Schütze, 2021a; Schick and Schutze, 2021; Gao et al., 2021; Tam et al., 2021)”；References 定位：PDF p41 条目“T. Schick and H. Schutze. It’s not just size that matters: Small language models are also few-shot learners, 2021.”（shadow P010_CITED072，另见 REV021：surname 被误解析为标题词“learners”）；结论=参考文献条目存在（无后缀 2021 版本），正文 (Schick and Schutze, 2021) 对应；告警源于该参考条目作者解析错误（surname=learners）致匹配失败；处置=REJECTED + final_action=null：所告“找不到对应条目”不成立，条目存在且被正文引用。
```

### C.128 review_item:P010_REV038（author_year_no_ref）

```
对象=review_item:P010_REV038（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=正文引用 schick 2021（suffix=b）在参考文献中找不到对应条目（metadata surname=schick、year=2021、suffix=b、candidates=[]）；正文定位：PDF p12 §3.2 原文“or generation (Schick and Schütze, 2021b)”；References 定位：PDF p41 条目“T. Schick and H. Schütze. Few-shot text generation with natural language instructions. In EMNLP, 2021b.”（shadow P010_CITED074，另见 REV023：surname 被误解析为 venue“EMNLP”）；结论=参考文献条目存在（EMNLP 2021b），正文 (Schick and Schütze, 2021b) 对应；告警源于该参考条目作者解析错误（surname=EMNLP）致匹配失败；处置=REJECTED + final_action=null：所告“找不到对应条目”不成立，条目存在且被正文引用。
```

### C.129 review_item:P010_REV039（author_year_no_ref）

```
对象=review_item:P010_REV039（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=正文引用 li 2021 在参考文献中找不到对应条目（metadata surname=li、year=2021、suffix=null、candidates=[]）；正文定位：PDF p12 §3.2 原文“or learning ‘soft-prompts’ (Lester et al., 2021; Li and Liang, 2021)”；References 定位：PDF p40 条目“X. L. Li and P. Liang. Prefix-tuning: Optimizing continuous prompts for generation. In ACL-IJCNLP, 2021.”（shadow P010_CITED052，另见 REV016：surname 被误解析为 venue“ACL-IJCNLP”）；结论=参考文献条目存在（Li and Liang, 2021），正文引用对应；告警源于该参考条目作者解析错误（surname=ACL-IJCNLP）致匹配失败；处置=REJECTED + final_action=null：所告“找不到对应条目”不成立，条目存在且被正文引用。
```

### C.130 review_item:P010_REV040（author_year_no_ref）

```
对象=review_item:P010_REV040（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=正文引用 scao 2021 在参考文献中找不到对应条目（metadata surname=scao、year=2021、suffix=null、candidates=[]）；正文定位：PDF p12 §3.2 原文“a method similar to Le Scao and Rush (2021)”；References 定位：PDF p39 条目“T. Le Scao and A. Rush. How many data points is a prompt worth? In NAACL-HLT, 2021.”（shadow P010_CITED045，另见 REV015：surname 被误解析为 venue“NAACL-HLT”）；结论=参考文献条目存在（Le Scao and Rush, 2021），正文引用对应；告警源于该参考条目作者解析错误（surname=NAACL-HLT）致匹配失败；处置=REJECTED + final_action=null：所告“找不到对应条目”不成立，条目存在且被正文引用。
```

### C.131 review_item:P010_REV041（author_year_no_ref）

```
对象=review_item:P010_REV041（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=正文引用 petroni 2020 在参考文献中找不到对应条目（metadata surname=petroni、year=2020、suffix=null、candidates=[]）；正文定位：PDF p13 §4.1.1 Knowledge-Intensive Language Tasks (KILT) 原文“First, we use the KILT evaluation suite (Petroni et al., 2020), containing 11 data sets corresponding to 5 tasks...”；References 定位：PDF p40 条目“F. Petroni, P. Lewis, A. Piktus, T. Rocktäschel, Y. Wu, A. H. Miller, and S. Riedel. How context affects language models’ factual predictions. arXiv:2005.04611, 2020.”（shadow P010_CITED059，另见 REV017：年份被误取为 2005）；结论=参考文献条目存在（Petroni et al., 2020；列表无独立 KILT 条目，正文将 Petroni et al., 2020 用于 KILT 评测套件属论文自身引文标注瑕疵，但作者-年份与唯一条目对应）；告警源于该条年份被误取为 2005（arXiv 编号 2005.04611）致匹配失败；处置=REJECTED + final_action=null：所告“找不到对应条目”不成立，条目存在（告警系年份抽取错误；正文/Petroni 2020 与参考标题的语义错位见备注，供后续引文质量评估）。
```

### C.132 review_item:P010_REV042（author_year_no_ref）

```
对象=review_item:P010_REV042（paper_id=P010；Zotero PDF《Izacard 等 - Atlas Few-shot Learning with Retrieval Augmented Language Models.pdf》，JMLR 24 (2023) 1–43）；告警=正文引用 pq 2010 在参考文献中找不到对应条目（metadata surname=pq、year=2010、suffix=null、candidates=[]）；正文定位：PDF p27 §6.2.1 Index Compression 原文“we explore the effect of Product Quantization (PQ, Jegou et al., 2010), a popular lossy compression technique on Atlas-3B’s accuracy”；References 定位：PDF p38 条目“H. Jegou, M. Douze, and C. Schmid. Product quantization for nearest neighbor search. IEEE TPAMI, 2010.”（shadow P010_CITED033）；结论=括号内 PQ 是 Product Quantization 的缩写，实际作者-年份引用为 Jegou et al., 2010，参考文献条目存在；自动解析把方法缩写误作作者姓氏；处置=REJECTED + final_action=null：不存在缺失的 pq 2010 条目，告警系方法缩写误识别为引用作者，不成立。
```

### C.133 review_item:P013_REV002（ref_entry_uncited）

```
对象=review_item:P013_REV002（paper_id=P013；Zotero PDF《Saad-Falcon 等 - 2024 - ARES An Automated Evaluation Framework for Retrieval-Augmented Generation Systems.pdf》，印刷页 338–354）；告警=References 第4条（Radford 2020）在正文未找到对应引用标记，未建 CITES（metadata position=4、surname=Radford）；正文定位：PDF 物理 p.5 §4.1 原文“For our in-context learning baseline, we use OpenAI’s gpt-3.5-turbo-16k, version 10/23, (Brown et al., 2020) in a zero/few-shot setting.”，正文引用为 Brown et al., 2020；References 定位：PDF 物理 p.9 左栏底部起为“Tom B. Brown, Benjamin Mann, Nick Ryder, Melanie Subbiah, …”，该长作者串跨到同页右栏顶部，续文为“Alec Radford, Ilya Sutskever, and Dario Amodei. 2020. Language models are few-shot learners.”，不在物理 p.10；原始 Markdown 中 Tom B. Brown 开头的作者串与 Alec Radford 开头的续段之间有空行分段；shadow P013_CITED004 的参考文献证据从“Alec Radford, Ilya Sutskever, and Dario Amodei. 2020. Language models are few-shot learners.”开始，aliases 为空，且 shadow 中没有以 Tom B. Brown 开头的被引实体，也没有 P013_CITED003；对这两段原文调用 parse_reference，前段因无年份返回 None，续段解析为姓氏 Radford、年份 2020、标题 Language models are few-shot learners；结论=正文引用与参考文献条目均实际存在，实际观察到长作者串在物理 p.9 跨栏并在原始 Markdown 中分段，第4条只保留了以 Radford 开头的续段，可能由该跨栏分段导致条目身份被记成 Radford，从而与正文 Brown et al., 2020 未对上；不能把该分段描述为已经生成两个独立被引实体；处置=REJECTED + final_action=null：所告“第4条（Radford 2020）在正文未找到引用标记/未建 CITES”不成立，引用关系成立。
```

### C.134 review_item:P013_REV003（ref_entry_uncited）

```
对象=review_item:P013_REV003（paper_id=P013；Zotero PDF《Saad-Falcon 等 - 2024 - ARES An Automated Evaluation Framework for Retrieval-Augmented Generation Systems.pdf》，印刷页 338–354）；告警=References 第41条（Santhanam 2022）在正文未找到对应引用标记，未建 CITES（metadata position=41、surname=Santhanam）；正文定位：PDF p.8 原文“we selected three different retrievers (BM25, OpenAI Ada embeddings with cosine similarity search, and ColBERTv2 (Santhanam et al., 2022)) and three different generative LLMs”，正文明确以作者-年份引用 ColBERTv2 (Santhanam et al., 2022)；References 定位：PDF p.11 条目“Keshav Santhanam, Omar Khattab, Jon Saad-Falcon, Christopher Potts, and Matei Zaharia. 2022. ColBERTv2: Effective and efficient retrieval via lightweight late interaction. In Proceedings of the 2022 Conference of the North American Chapter of the Association for Computational Linguistics: Human Language Technologies, pages 3715–3734, Seattle, United States. Association for Computational Linguistics.”；结论=正文有对应引用且参考文献存在匹配条目，引用关系成立；处置=REJECTED + final_action=null：所告“在正文未找到对应引用标记/未建 CITES”不成立。
```

### C.135 review_item:P013_REV004（ref_entry_uncited）

```
对象=review_item:P013_REV004（paper_id=P013；Zotero PDF《Saad-Falcon 等 - 2024 - ARES An Automated Evaluation Framework for Retrieval-Augmented Generation Systems.pdf》，印刷页 338–354）；告警=References 第43条（Team 2023）在正文未找到对应引用标记，未建 CITES（metadata position=43、surname=Team）；正文定位：PDF p.8 原文“three different generative LLMs (MPT-7b-Instruct (Team, 2023), GPT-3.5-Turbo, and GPT-4)”，正文以“(Team, 2023)”引用 MosaicML NLP Team 2023；References 定位：PDF p.11 条目“MosaicML NLP Team. 2023. Introducing mpt-30b: Raising the bar for open-source foundation models. Accessed: 2023-06-22.”（shadow P013_CITED043）；结论=正文引用中的“Team, 2023”对应参考文献作者“MosaicML NLP Team. 2023”，引用关系成立（正文中 MPT-7b-Instruct 为模型名，条目题名 MPT-30B 为同一团队 2023 技术报告）；处置=REJECTED + final_action=null：所告“在正文未找到对应引用标记/未建 CITES”不成立。
```

### C.136 review_item:P013_REV005（author_year_no_ref）

```
对象=review_item:P013_REV005（paper_id=P013；Zotero PDF《Saad-Falcon 等 - 2024 - ARES An Automated Evaluation Framework for Retrieval-Augmented Generation Systems.pdf》，印刷页 338–354）；告警=正文引用 brown 2020 在参考文献中找不到对应条目（metadata surname=brown、year=2020、candidates=[]）；正文定位：PDF 物理 p.5 §4.1 原文“For our in-context learning baseline, we use OpenAI’s gpt-3.5-turbo-16k, version 10/23, (Brown et al., 2020) in a zero/few-shot setting.”；References 定位：PDF 物理 p.9 左栏底部起为“Tom B. Brown, Benjamin Mann, Nick Ryder, Melanie Subbiah, Jared Kaplan, …”，作者串跨到同页右栏顶部，续文为“Alec Radford, Ilya Sutskever, and Dario Amodei. 2020. Language models are few-shot learners.”，完整标题为 Language models are few-shot learners；原始 Markdown 中这两段之间有空行分段；shadow P013_CITED004 的证据从 Alec Radford 开始，aliases 为空；源码核对：cites_channel.py 的正文引用键与 references_parser.py 的参考文献键都使用 surname.casefold()，build_reference_index 按 identity.key 建索引，匹配处为 index.get(key.key)；aliases 在匹配之后写入实体，未匹配时为空；对分段原文调用 parse_reference，Tom B. Brown 前段返回 None，Alec Radford 续段得到键 (radford, 2020, None)；结论=正文引用与参考文献条目均存在；不能把失败归因为小写 brown 与 Brown 的大小写差异，也不能把匹配后产生的空 aliases 当作失败原因；实际观察到长作者串跨栏并在原始 Markdown 中分段，可解析续段的首作者成为 Radford，可能由此导致正文 brown 2020 无法命中该条；处置=REJECTED + final_action=null：所告“参考文献找不到对应条目”不成立，引用关系成立。
```

### C.137 review_item:P013_REV006（author_year_no_ref）

```
对象=review_item:P013_REV006（paper_id=P013；Zotero PDF《Saad-Falcon 等 - 2024 - ARES An Automated Evaluation Framework for Retrieval-Augmented Generation Systems.pdf》，印刷页 338–354）；告警=正文引用 bm25 2022 在参考文献中找不到对应条目（metadata surname=bm25、year=2022、candidates=[]）；正文定位：PDF p.3 §3.1 原文“we use BM25 to retrieve the top-10 passages similar to the passage and sample from them for our context relevance strong negatives.”，p.8 原文“we selected three different retrievers (BM25, OpenAI Ada embeddings with cosine similarity search, and ColBERTv2 (Santhanam et al., 2022))”；References 定位：p.8 同句中的年份 2022 实属紧随其后的“ColBERTv2 (Santhanam et al., 2022)”（对应 p.11 Santhanam 2022 条目，已见 REV003），BM25 全文仅作为检索方法名出现，无作者-年份引用；结论=“bm25 2022”并非作者-年份引用，系解析器把检索器列表中的 BM25 与相邻 ColBERTv2 的年份 2022 误配为一条引用，不存在应建而未建的 CITES；处置=REJECTED + final_action=null：告警对象“bm25 2022”不构成缺失引用。
```

### C.138 review_item:P013_REV007（author_year_no_ref）

```
对象=review_item:P013_REV007（paper_id=P013；Zotero PDF《Saad-Falcon 等 - 2024 - ARES An Automated Evaluation Framework for Retrieval-Augmented Generation Systems.pdf》，印刷页 338–354）；告警=正文引用 mpt-7b-instruct 2023 在参考文献中找不到对应条目（metadata surname=mpt-7b-instruct、year=2023、candidates=[]）；正文定位：PDF p.8 原文“three different generative LLMs (MPT-7b-Instruct (Team, 2023), GPT-3.5-Turbo, and GPT-4)”；References 定位：PDF p.11 条目“MosaicML NLP Team. 2023. Introducing mpt-30b: Raising the bar for open-source foundation models. Accessed: 2023-06-22.”（同 REV004）；结论=MPT-7b-Instruct 是生成式 LLM 模型名而非作者，紧随其后的“(Team, 2023)”才是作者-年份引用，对应 MosaicML NLP Team 2023 条目；处置=REJECTED + final_action=null：告警系把模型名误解析为引用姓氏，实际引用与条目均存在（同 REV004）。
```

### C.139 review_item:P014_REV002（ref_entry_uncited）

```
对象=review_item:P014_REV002（paper_id=P014；Zotero PDF《Sun 等 - 2018 - Open Domain Question Answering Using Early Fusion of Knowledge Bases and Text.pdf》，印刷页 4231–4242）；告警=References 第3条（Baudiš 2015）在正文未找到对应引用标记，未建 CITES（metadata position=3、surname=Baudiš，末字符为 U+0161 LATIN SMALL LETTER S WITH CARON）；正文定位：PDF 物理 p.2 §2 原文含“(Ferrucci et al., 2010; Baudiš, 2015)”，PDF 文本层此处为 s 加 U+030C COMBINING CARON；References 定位：PDF 物理 p.10 条目“Petr Baudiš. 2015. Yodaqa: a modular question answering system pipeline. In POSTER 2015-19th International Student Conference on Electrical Engineering, pages 1156–1165.”，PDF 文本层同样为 s 加 U+030C；原始 Markdown 正文写作 Baudiş，末字符为 U+015F LATIN SMALL LETTER S WITH CEDILLA，原始 Markdown 参考文献及 shadow P014_CITED003 写作 Baudiš，末字符为 U+0161，aliases 为空；源码核对：匹配键只做 surname.casefold()，未见 NFC/NFD 规范化；aliases 在匹配后写入，空 aliases 不是匹配失败原因；字符核对：NFC 可将 s 加 U+030C 规范为 U+0161 的 š，但 U+015F 的 ş 与 U+0161 的 š 经 NFC 或 casefold 后仍不相同；用原始 Markdown 复现，正文引用键为 (baudiş, 2015, None)，参考文献键为 (baudiš, 2015, None)；结论=正文引用与参考文献条目均存在；PDF 文本层的正文和参考文献彼此同为分解形式的 caron，不能把 PDF 文本层内部差异说成失败原因；实际观察到的是原始 Markdown 正文的 U+015F 与参考文献及本条 metadata 的 U+0161 不一致，可能由此导致作者年键未命中；处置=REJECTED + final_action=null：所告“References 第3条在正文未找到对应引用标记/未建 CITES”不成立，引用关系成立。
```

### C.140 review_item:P014_REV003（author_year_no_ref）

```
对象=review_item:P014_REV003（paper_id=P014；Zotero PDF《Sun 等 - 2018 - Open Domain Question Answering Using Early Fusion of Knowledge Bases and Text.pdf》，印刷页 4231–4242）；告警=正文引用 bidaf 2017 在参考文献中找不到对应条目（metadata surname=bidaf、year=2017、candidates=[]）；正文定位：PDF p.1 原文“models which operate on these patterns (e.g. BiDAF (Seo et al., 2017)) do not generalize beyond their training domains”；References 定位：PDF p.11 条目“Minjoon Seo, Aniruddha Kembhavi, Ali Farhadi, and Hannaneh Hajishirzi. 2017. Bidirectional attention flow for machine comprehension. ICLR.”（shadow P014_CITED037）；结论=BiDAF 是模型名而非作者，紧随其后的“(Seo et al., 2017)”才是作者-年份引用，对应参考文献 Seo et al. 2017 的 Bidirectional attention flow（BiDAF）条目；处置=REJECTED + final_action=null：告警系把模型名误解析为引用姓氏，不存在缺失条目，实际引用关系成立。
```

### C.141 review_item:P014_REV004（author_year_no_ref）

```
对象=review_item:P014_REV004（paper_id=P014；Zotero PDF《Sun 等 - 2018 - Open Domain Question Answering Using Early Fusion of Knowledge Bases and Text.pdf》，印刷页 4231–4242）；告警=正文引用 baudiş 2015 在参考文献中找不到对应条目（metadata surname=baudiş、year=2015、candidates=[]，surname 末字符为 U+015F LATIN SMALL LETTER S WITH CEDILLA）；正文定位：PDF 物理 p.2 §2 的 PDF 文本层为“Baudiš, 2015”，即 s 加 U+030C；原始 Markdown 正文为“Baudiş, 2015”，末字符为 U+015F，与本条 metadata 一致；References 定位：PDF 物理 p.10 的 PDF 文本层为“Petr Baudiš. 2015. Yodaqa: a modular question answering system pipeline.”，同样是 s 加 U+030C；原始 Markdown 参考文献及 shadow P014_CITED003 为“Petr Baudiš. 2015.”，末字符为 U+0161，aliases 为空；源码核对：正文引用键与参考文献键都只使用 surname.casefold()，没有把 ş 与 š 归一成同一字符；aliases 在匹配之后生成；NFC 可以把 s 加 U+030C 变成 š，但不能把 U+015F 变成 U+0161；用原始 Markdown 复现，正文键为 (baudiş, 2015, None)，参考文献键为 (baudiš, 2015, None)；结论=正文引用与参考文献条目均存在；不能归因为单纯大小写，也不能把空 aliases 当作直接原因，更不能认为所有 Unicode 差异都能通过 NFC 消除；实际观察到原始 Markdown 正文及本条 metadata 使用 U+015F，参考文献使用 U+0161，可能由此导致正文 baudiş 2015 未命中参考文献条目；处置=REJECTED + final_action=null：所告“参考文献中找不到对应条目”不成立，引用关系成立。
```

### C.142 review_item:P015_REV002（numeric_multiple_problems）

```
对象=review_item:P015_REV002（paper_id=P015；Zotero PDF《Sun 等 - 2019 - PullNet Open Domain Question Answering with Iterative Retrieval on Knowledge Bases and Text.pdf》，印刷页 2380–2390）；告警=该篇有 3 个数字引用编号，但参考文献编号无法建立映射，全部未建边（metadata numbers=[0, 1, 11]、problems=[]）；逐数字核查：数字 0 与 1 见于 PDF 物理 p.4 原文“This dot-product is then passed through a sigmoid function to bring it into a range of [0, 1]”，data/raw/P015_clean.md 中同样存在“[0, 1]”，系相似度输出范围的数学区间，不是引用编号；数字 11 见于 PDF 物理 p.8 正文“using one high-end GPU.11”，对应同页页底脚注“11 To be fair to GRAFT-Net, we used a fast in-memory implementation of PageRank-Nibble (based on SciPy sparse matrices), which takes about 40 minutes.”；原始 Markdown 对应标记为 “GPU.” 后的脚注 “$^{[11]}$”；PDF 物理 p.3 Algorithm 1 第 11 行和物理 p.8 的 11.7% 只是排查过的上下文，不是该数字引用告警中 11 的提取来源；References 定位：PDF 的 References 从物理 p.9 开始，延续到物理 p.11，物理 p.8 尚未进入 References，原备注中的 p.8–11 不准确；该列表为作者-年份形式；shadow 中被引实体共 43 个、CITES 关系共 43 条，编号从 P015_CITED001 到 P015_CITED044 但缺少 P015_CITED006，不是 44 个连续实体；结论=告警所列 0 和 1 是数学区间，11 是脚注标记，均不能证明存在未映射的数字文献引用；处置=REJECTED + final_action=null：所告“数字引用编号无法建立映射/全部未建边”不成立。
```

### C.143 review_item:P016_REV002（ref_entry_uncited）

```
对象=review_item:P016_REV002，ref_entry_uncited，列表位置10，surname=Chen，年份2024。告警称References第10条在正文未找到对应引用。PDF物理页4 §4.2写“two sentence embedding models (all-mpnet-base-v2 and BGE-M3 (Chen et al. 2024))”，这是正文作者年引用。物理页8参考文献左栏“Chen, J., Xiao, S., Zhang, P.; et al. 2024. BGE M3-”，与正文BGE-M3的Chen et al. 2024对应。已查正文页1–7及参考文献页8–9中的Chen、BGE-M3和2024，并区分同页其他Chen作者条目。该条目实际被引用，未引用告警不成立。结论REJECTED，final_action=null。不新增CITES。
```

### C.144 review_item:P016_REV003（ref_entry_uncited）

```
对象=review_item:P016_REV003，ref_entry_uncited，列表位置11，Chughtai 2023。PDF物理页2左栏跨行写“Chughtai, Chan, and Nanda (2023) study the universality hypothesis”。物理页8参考文献“Chughtai, B., Chan, L.; and Nanda, N. 2023. A Toy Model of Uni-”。正文作者顺序Chughtai, Chan, and Nanda与该条目一致。已检查正文及参考文献中的Chughtai变体。条目已被引用，告警不成立。结论REJECTED，final_action=null。
```

### C.145 review_item:P016_REV004（ref_entry_uncited）

```
对象=review_item:P016_REV004，ref_entry_uncited，列表位置34，Nanda 2022。PDF物理页2右栏“(Nanda and Bloom 2022; Ferrando and Voita”，下一物理页3左栏续“2024; Tufanov et al. 2024)”。物理页9参考文献“Nanda, N.; and Bloom, J. 2022. TransformerLens.”。同页另有“Nanda, N., Chan, L., Lieberum, T.; et al. 2023”，以及正文p.2“Nanda et al. (2023)”，那是另一篇，不能代替2022条目。位置34对应的是Nanda and Bloom 2022，正文已引用。告警不成立。结论REJECTED，final_action=null。
```

### C.146 review_item:P016_REV005（ref_entry_uncited）

```
对象=review_item:P016_REV005，ref_entry_uncited，列表位置52，Tufanov 2024。引用跨页：PDF物理页2右栏末“(Nanda and Bloom 2022; Ferrando and Voita”，物理页3左栏首“2024; Tufanov et al. 2024)”。物理页9参考文献“Tufanov, I., Hambardzumyan, K., Ferrando, J.; and Voita, E. 2024.”。已按跨页续行核对，不是单页检索失败。该条目在正文被引用，告警不成立。结论REJECTED，final_action=null。
```

### C.147 review_item:P016_REV006（ref_entry_uncited）

```
对象=review_item:P016_REV006，ref_entry_uncited，列表位置53，surname记为Maaten，2008。PDF物理页6右栏“We use t-SNE (Van der Maaten and Hinton 2008) to search patterns in the information flows”。物理页9参考文献“Van der Maaten, L.; and Hinton, G. 2008. Visualizing data using t-SNE.”。复合姓氏前缀Van der在正文和参考文献中都完整出现；工作表surname只截到Maaten。已对照渲染页核对姓氏前缀，并检索Van der Maaten、Maaten和t-SNE。位置53的t-SNE条目已被正文引用。告警不成立。结论REJECTED，final_action=null。
```

### C.148 review_item:P016_REV007（author_year_no_ref）

```
对象=review_item:P016_REV007，author_year_no_ref，metadata surname=geva，year=2021，工作表没有直接surface。回到PDF定位：物理页6右栏“ories are stored in the middle layer FFN (Geva et al. 2021).”，这是文献引用。物理页8参考文献“Geva, M., Schuster, R., Berant, J.; and Levy, O. 2021. Transformer Feed-Forward Layers Are Key-Value Memories.”。作者Geva、年份2021与正文一致，且该页讨论FFN存储，与条目主题相符。已检索Geva、geva和2021。正文引用存在对应参考文献，告警不成立。结论REJECTED，final_action=null。
```

### C.149 review_item:P016_REV008（author_year_no_ref）

```
对象=review_item:P016_REV008，author_year_no_ref，正文surface记为van 2008。PDF物理页6右栏实际写法是“t-SNE (Van der Maaten and Hinton 2008)”。物理页9参考文献是“Van der Maaten, L.; and Hinton, G. 2008. Visualizing data using t-SNE.”。van是复合姓氏Van der Maaten的前缀，不是另一位只姓Van的作者。该引用与位置53的Maaten 2008条目是同一篇t-SNE文献，但本条是作者年缺项告警，需单独核对：正文引用和参考文献条目都在。已检索van、Van der Maaten、Maaten、t-SNE和2008。对应条目存在，告警不成立。结论REJECTED，final_action=null。
```

### C.150 review_item:P017_REV002（ref_entry_uncited）

```
对象=review_item:P017_REV002，ref_entry_uncited，工作表列表位置8，AUER 2007。列表位置8与印刷编号[8]一致。p.7 Table 1 的 References 列写“DBpedia [8]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.28 “[8] Auer ... Dbpedia: A nucleus for a web of open data.”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.151 review_item:P017_REV003（ref_entry_uncited）

```
对象=review_item:P017_REV003，ref_entry_uncited，工作表列表位置13，BAZHENOV 2024。列表位置13与印刷编号[13]一致。p.23 Table 6 的 Graph Tasks 行列出“TabGraphs [13]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.28 “[13] Bazhenov ... Tabgraphs”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.152 review_item:P017_REV004（ref_entry_uncited）

```
对象=review_item:P017_REV004，ref_entry_uncited，工作表列表位置18，BISK 2020。列表位置18对应的条目印刷编号是[19]，不能把位置18当成正文编号。p.7 Table 1 写“PIQA [19]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.28 “[19] Bisk ... PIQA: reasoning about physical commonsense”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.153 review_item:P017_REV005（ref_entry_uncited）

```
对象=review_item:P017_REV005，ref_entry_uncited，工作表列表位置20，BORDES 2015。列表位置20对应印刷编号[21]。p.23 Table 6 写“SimpleQuestion [21]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.28 “[21] Bordes ... Large-scale simple question answering with memory networks”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.154 review_item:P017_REV006（ref_entry_uncited）

```
对象=review_item:P017_REV006，ref_entry_uncited，工作表列表位置24，CHAKRABORTY 2024。列表位置24对应印刷编号[25]。表内标签是MHGRN，参考文献题名是Chakraborty 2024；本条判断的是该条目是否出现引用标记，正文确实印有[25]。p.21 Table 5 写“MHGRN [25]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.28 “[25] Chakraborty, A. Multi-hop question answering over knowledge graphs using large language models, 2024.”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.155 review_item:P017_REV007（ref_entry_uncited）

```
对象=review_item:P017_REV007，ref_entry_uncited，工作表列表位置31，CHENG 2024。列表位置31对应印刷编号[33]。p.21 Table 5 写“Temple-MQA [33]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.28 “[33] Cheng ... Multi-hop question answering under temporal knowledge editing”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.156 review_item:P017_REV008（ref_entry_uncited）

```
对象=review_item:P017_REV008，ref_entry_uncited，工作表列表位置32，CHENG 2021。列表位置32对应印刷编号[34]。p.23 Table 6 写“HiTab [34]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.28 “[34] Cheng ... Hitab: A hierarchical table dataset”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.157 review_item:P017_REV009（ref_entry_uncited）

```
对象=review_item:P017_REV009，ref_entry_uncited，工作表列表位置34，Choudhary 2024。列表位置34对应印刷编号[36]。p.14 Table 3 写“Lark [36]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.28 “[36] Choudhary and Reddy. Complex logical reasoning over knowledge graphs using large language models, 2024.”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.158 review_item:P017_REV010（ref_entry_uncited）

```
对象=review_item:P017_REV010，ref_entry_uncited，工作表列表位置56，FENG 2020。列表位置56对应印刷编号[58]。p.10 Table 2 与 p.21 Table 5 均写“MHKG [58]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.29 “[58] Feng ... Scalable multi-hop relational reasoning for knowledge-aware question answering”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.159 review_item:P017_REV011（ref_entry_uncited）

```
对象=review_item:P017_REV011，ref_entry_uncited，工作表列表位置76，HOFFART 2011。列表位置76对应印刷编号[78]。p.10 Table 2 写“Conll [78]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.30 “[78] Hoffart ... Robust disambiguation of named entities in text”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.160 review_item:P017_REV012（ref_entry_uncited）

```
对象=review_item:P017_REV012，ref_entry_uncited，工作表列表位置87，JIANG 2023。列表位置87对应印刷编号[90]。p.21 Table 5 写“StructGPT [90]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.30 “[90] Jiang ... Structgpt”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.161 review_item:P017_REV013（ref_entry_uncited）

```
对象=review_item:P017_REV013，ref_entry_uncited，工作表列表位置90，JIANG 2019。列表位置90对应印刷编号[93]。表内写作Freebase，条目是FreebaseQA；引用标记[93]仍指向该条。p.7 Table 1 写“Freebase [93]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.30 “[93] Jiang ... Freebaseqa: A new factoid QA data set matching trivia-style question-answer pairs with freebase”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.162 review_item:P017_REV014（ref_entry_uncited）

```
对象=review_item:P017_REV014，ref_entry_uncited，工作表列表位置100，JOSHI 2017。列表位置100对应印刷编号[103]。p.7 Table 1 与 p.23 Table 6 均写“TriviaQA [103]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.31 “[103] Joshi ... Triviaqa”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.163 review_item:P017_REV015（ref_entry_uncited）

```
对象=review_item:P017_REV015，ref_entry_uncited，工作表列表位置103，Kim 2023。列表位置103对应印刷编号[106]。p.7 Table 1 写“FactKG [106]”，p.23 写“FACTKG [106]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.31 “[106] Kim ... Factkg”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.164 review_item:P017_REV016（ref_entry_uncited）

```
对象=review_item:P017_REV016，ref_entry_uncited，工作表列表位置105，KWIATKOWSKI 2019。列表位置105对应印刷编号[108]。p.23 Table 6 写“NQ [108]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.31 “[108] Kwiatkowski ...”自然问题数据集条目。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.165 review_item:P017_REV017（ref_entry_uncited）

```
对象=review_item:P017_REV017，ref_entry_uncited，工作表列表位置115，LI 2024。列表位置115对应印刷编号[118]。p.14 Table 3 与 p.17 Table 4 均写“UniOQA [118]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.31 “[118] Li ... Unioqa”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.166 review_item:P017_REV018（ref_entry_uncited）

```
对象=review_item:P017_REV018，ref_entry_uncited，工作表列表位置118，LIN 2021。列表位置118对应印刷编号[121]。p.7 Table 1 写“RiddleSense [121]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.31 “[121] Lin ... Riddlesense”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.167 review_item:P017_REV019（ref_entry_uncited）

```
对象=review_item:P017_REV019，ref_entry_uncited，工作表列表位置120，LIU 2024。列表位置120对应印刷编号[123]。p.10 Table 2、p.14 Table 3、p.21 均写“KELP [123]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.31 “[123] Liu ... Knowledge graph-enhanced large language models via path selection”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.168 review_item:P017_REV020（ref_entry_uncited）

```
对象=review_item:P017_REV020，ref_entry_uncited，工作表列表位置128，LUO 2024。列表位置128对应印刷编号[130]。p.7 Table 1 与 p.17 Table 4 均写“ChatKBQA [130]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.32 “[130] Luo ... Chatkbqa”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.169 review_item:P017_REV021（ref_entry_uncited）

```
对象=review_item:P017_REV021，ref_entry_uncited，工作表列表位置131，LYU 2024。列表位置131对应印刷编号[133]。p.23 Table 6 写“CRUD-RAG [133]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.32 “[133] Lyu ... Crud-rag”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.170 review_item:P017_REV022（ref_entry_uncited）

```
对象=review_item:P017_REV022，ref_entry_uncited，工作表列表位置133，Ma 2023。列表位置133对应印刷编号[135]。p.17 Table 4 写“QR-LLM [135]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.32 “[135] Ma ... Query rewriting for retrieval-augmented large language models, 2023.”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.171 review_item:P017_REV023（ref_entry_uncited）

```
对象=review_item:P017_REV023，ref_entry_uncited，工作表列表位置137，MIHAYLOV 2018。列表位置137对应印刷编号[139]。p.7 Table 1 写“OpenbookQA [139]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.32 “[139] Mihaylov ... Can a suit of armor conduct electricity?”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.172 review_item:P017_REV024（ref_entry_uncited）

```
对象=review_item:P017_REV024，ref_entry_uncited，工作表列表位置146，ONOE 2021。列表位置146对应印刷编号[148]。p.7 Table 1 与 p.23 Table 6 均写“CREAK [148]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.32 “[148] Onoe ... CREAK”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.173 review_item:P017_REV025（ref_entry_uncited）

```
对象=review_item:P017_REV025，ref_entry_uncited，工作表列表位置153，PENG 2024。列表位置153对应印刷编号[155]。p.10 Table 2 写“RA-SIM [155]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.32 “[155] Peng and Yang. Connecting the dots: Inferring patent phrase similarity with retrieved phrase graphs, 2024.”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.174 review_item:P017_REV026（ref_entry_uncited）

```
对象=review_item:P017_REV026，ref_entry_uncited，工作表列表位置154，PEREVALOV 2022。列表位置154对应印刷编号[156]。p.7 Table 1 写“QALD-9-plus [156]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.32 “[156] Perevalov ... Qald-9-plus”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.175 review_item:P017_REV027（ref_entry_uncited）

```
对象=review_item:P017_REV027，ref_entry_uncited，工作表列表位置155，PETRONI 2021。列表位置155对应印刷编号[157]。p.23 Table 6 写“KILT [157]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.32 “[157] Petroni ... KILT”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.176 review_item:P017_REV028（ref_entry_uncited）

```
对象=review_item:P017_REV028，ref_entry_uncited，工作表列表位置158，QIAN 2024。列表位置158对应印刷编号[160]。表内标签UltraDomain与条目题名MemoRAG不同，但印刷编号[160]出现在正文表格中。p.23 Table 6 写“UltraDomain [160]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.33 “[160] Qian ... Memorag: Moving towards next-gen rag via memory-inspired knowledge discovery”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.177 review_item:P017_REV029（ref_entry_uncited）

```
对象=review_item:P017_REV029，ref_entry_uncited，工作表列表位置162，SAP 2019。列表位置162对应印刷编号[164]，不是印刷编号[162]。同姓同年的另一条Sap是下一条。p.7 Table 1 写“ATOMIC [164]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.33 “[164] Sap ... ATOMIC: an atlas of machine commonsense for if-then reasoning”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.178 review_item:P017_REV030（ref_entry_uncited）

```
对象=review_item:P017_REV030，ref_entry_uncited，工作表列表位置163，SAP 2019。列表位置163对应印刷编号[165]。与REV029的ATOMIC [164]是两篇不同作品，分别有自己的编号。p.7 Table 1 写“SocialIQA [165]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.33 “[165] Sap ... Socialiqa: Commonsense reasoning about social interactions, 2019.”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.179 review_item:P017_REV031（ref_entry_uncited）

```
对象=review_item:P017_REV031，ref_entry_uncited，工作表列表位置167，SEN 2022。列表位置167对应印刷编号[169]。p.7 Table 1 与 p.23 Table 6 均写“Mintaka [169]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.33 “[169] Sen ... Mintaka”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.180 review_item:P017_REV032（ref_entry_uncited）

```
对象=review_item:P017_REV032，ref_entry_uncited，工作表列表位置173，SUCHANEK 2007。列表位置173对应印刷编号[175]。p.7 Table 1 写“Yago [175]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.33 “[175] Suchanek ... Yago: a core of semantic knowledge”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.181 review_item:P017_REV033（ref_entry_uncited）

```
对象=review_item:P017_REV033，ref_entry_uncited，工作表列表位置177，Sun 2024。列表位置177对应印刷编号[179]。p.14 Table 3 与 p.17 Table 4 均写“ODA [179]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.33 “[179] Sun ... Oda: Observation-driven agent”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.182 review_item:P017_REV034（ref_entry_uncited）

```
对象=review_item:P017_REV034，ref_entry_uncited，工作表列表位置179，TALMOR 2018。列表位置179对应印刷编号[181]。p.7 Table 1 与 p.23 Table 6 均写“CWQ [181]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.33 “[181] Talmor and Berant. The web as a knowledge-base for answering complex questions”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.183 review_item:P017_REV035（ref_entry_uncited）

```
对象=review_item:P017_REV035，ref_entry_uncited，工作表列表位置180，TALMOR 2019。列表位置180对应印刷编号[182]。p.7 Table 1 写“CommonsenseQA [182]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.33 “[182] Talmor ... Commonsenseqa”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.184 review_item:P017_REV036（ref_entry_uncited）

```
对象=review_item:P017_REV036，ref_entry_uncited，工作表列表位置185，TAUNK 2023。列表位置185对应印刷编号[187]。p.17 Table 4 写“GrapeQA [187]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.33 “[187] Taunk ... Grapeqa”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.185 review_item:P017_REV037（ref_entry_uncited）

```
对象=review_item:P017_REV037，ref_entry_uncited，工作表列表位置205，Wu 2024。列表位置205对应印刷编号[207]。p.23 Table 6 写“STARK [207]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.34 “[207] Wu ... Stark”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.186 review_item:P017_REV038（ref_entry_uncited）

```
对象=review_item:P017_REV038，ref_entry_uncited，工作表列表位置209，YAN 2023。列表位置209对应印刷编号[211]。p.23 Table 6 写“CS-TAG [211]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.34 “[211] Yan ... A comprehensive study on text-attributed graphs”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.187 review_item:P017_REV039（ref_entry_uncited）

```
对象=review_item:P017_REV039，ref_entry_uncited，工作表列表位置213，YANG 2024。列表位置213对应印刷编号[215] Graphusion，不是印刷编号[213]。印刷[213]是另一篇Yang的LLM综述，由REV046单独核对。p.23 Table 6 写“TutorQA [215]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.34 “[215] Yang, R. ... Graphusion: A rag framework for knowledge graph construction with a global perspective”。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.188 review_item:P017_REV040（ref_entry_uncited）

```
对象=review_item:P017_REV040，ref_entry_uncited，工作表列表位置215，YANG 2024。列表位置215对应印刷编号[217]。与REV039的Graphusion [215]不是同一作品。p.23 Table 6 写“CRAG [217]”。页面渲染核对了该表References列，编号紧跟对应名称，不是跨栏错位。参考文献见p.34 “[217] Yang, X. ...”CRAG基准条目。该印刷编号在正文或表格中出现，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.189 review_item:P017_REV041（author_year_no_ref）

```
对象=review_item:P017_REV041，author_year_no_ref，抽取surface记为january 2026，candidates为空。PDF物理页1页眉写“arXiv:2504.10499v2 [cs.IR] 21 Jan 2026”。同页ACM引用格式写“Zulun Zhu, Tiancheng Huang, Kai Wang, Junda Ye, Xinghe Chen, and Siqiang Luo. 2026. Graph-based Approaches and Functionalities in Retrieval-Augmented Generation: A Comprehensive Survey. 1, 1 (January 2026), 41 pages.”这里的January 2026是本文自身的出版年月，不是对另一篇文献的作者年引用。参考文献中没有、也不需要一篇以january为作者的2026条目。该告警把日期误当成文献引用，问题不成立。结论REJECTED，final_action=null。
```

### C.190 review_item:P017_REV042（numeric_no_ref）

```
对象=review_item:P017_REV042，numeric_no_ref，工作表surface为$[6]$，指向编号6。PDF物理页18正文写“Self-RAG [6] trains a model to retrieve, generate, and critique using reflection tokens”。物理页28参考文献写“[6] Asai, A., Wu, Z., Wang, Y., Sil, A., and Hajishirzi, H. Self-rag: Learning to retrieve, generate, and critique through self-reflection.”印刷编号[6]存在，且与正文Self-RAG对应。工作表里的美元符号是记录形式，PDF正文此处是方括号编号。告警称参考文献没有该编号，与PDF不符。结论REJECTED，final_action=null。
```

### C.191 review_item:P017_REV043（numeric_no_ref）

```
对象=review_item:P017_REV043，numeric_no_ref，surface为[16]，指向编号16。PDF物理页14 Table 3写“GOT [16]”，p.17 Table 4写“GOT [16]”，p.19写“GoT [16] effectively leverages a tree pipeline”。物理页28参考文献写“[16] Besta, M., Blach, N., Kubicek, A., ... Graph of thoughts”。编号[16]在PDF参考文献中存在。本条只判断数字缺项告警是否成立。历史relation:P017_R026在B1已被REJECTED，涉及正文[15]与目标[16]的作品匹配，是另一个问题；本条不重开、不改写该B1裁决。结论REJECTED，final_action=null。
```

### C.192 review_item:P017_REV044（numeric_no_ref）

```
对象=review_item:P017_REV044，numeric_no_ref，surface为[28]，指向编号28。PDF物理页14写“LLaGA [28]”，p.21表格也写“LLaGA [28]”。物理页28参考文献写“[28] Chen, R., Zhao, T., Jaiswal, A., Shah, N., and Wang, Z. Llaga: Large language and graph assistant, 2024.”编号[28]在PDF中存在并对应LLaGA。历史relation:P017_R034在B1已被REJECTED，涉及正文[27,69]与目标[28]的作品不匹配，与本条“参考文献是否缺少编号28”不是同一复核问题。不因编号存在而推翻B1。结论REJECTED，final_action=null。
```

### C.193 review_item:P017_REV045（numeric_no_ref）

```
对象=review_item:P017_REV045，numeric_no_ref，surface为$[17, 72, 84, 140, 144, 145, 213, 238]$，本条只核验其中的84。PDF物理页3写“A large number of surveys [17, 72, 84, 140, 144, 145, 213, 238] have explored LLMs from various perspectives”。物理页30参考文献写“[84] Huang, J., and Chang, K. C.-C. Towards reasoning in large language models: A survey. arXiv preprint arXiv:2212.10403 (2022).”PDF存在印刷编号[84]。对照用的Markdown在[83]与[85]之间没有这一行，这是转换文本缺条，不能当成PDF原文缺失。本条不代替REV046对213的判断。告警称参考文献没有编号84，不成立。结论REJECTED，final_action=null。
```

### C.194 review_item:P017_REV046（numeric_no_ref）

```
对象=review_item:P017_REV046，numeric_no_ref，surface与REV045相同，为$[17, 72, 84, 140, 144, 145, 213, 238]$，本条只核验其中的213。PDF物理页3除上述多重引用外，还写“Early works [72, 213]”。物理页34参考文献写“[213] Yang, J., Jin, H., Tang, R., Han, X., Feng, Q., Jiang, H., Yin, B., and Hu, X. Harnessing the power of llms in practice: A survey on chatgpt and beyond.”印刷编号[213]存在。REV039的列表位置213对应的是印刷编号[215] Graphusion，与本条印刷编号[213]不是同一条目。不能因列表位置213而把印刷[213]判为缺失。结论REJECTED，final_action=null。
```

### C.195 review_item:P018_REV002（author_year_no_ref）

```
对象=review_item:P018_REV002，author_year_no_ref，surname=turbo，year=2024。告警称正文引用turbo 2024找不到参考文献。PDF物理页7写“GPT-4 Turbo (gpt-4-turbo-2024-04-09) [1]”。这里的2024是模型版本号gpt-4-turbo-2024-04-09的一部分，turbo是模型名GPT-4 Turbo的一部分，不是作者姓氏。该处真正的文献标记是数字引用[1]，不是作者年引用。已检索turbo、gpt-4-turbo和2024，并查看p.7–9及p.20中的GPT-4 Turbo。它不是缺失参考文献的作者年引用。告警不成立。结论REJECTED，final_action=null。
```

### C.196 review_item:P018_REV003（author_year_no_ref）

```
对象=review_item:P018_REV003，author_year_no_ref，surname=shrew，year=2002。PDF物理页18附录示例问题写“Question: Who authored The Taming of the Shrew (published in 2002)?”，下一处预测写“The author to The Taming of the Shrew is Roma Shakespeare.”。Shrew是剧名The Taming of the Shrew的一部分，2002是该示例问题里的出版年份，不是作者年文献引用。已检索shrew和2002，正文及附录没有把shrew当作文献作者。告警把示例问题误识别为引用。告警不成立。结论REJECTED，final_action=null。
```

### C.197 review_item:P018_REV004（numeric_no_ref）

```
对象=review_item:P018_REV004，numeric_no_ref，surface=$[5]$，number=5。告警称正文数字引用[5]在参考文献中没有该编号。PDF物理页2写“real-world search engine—the Brave Search API [5]”；p.5写“Brave search API [5]”；p.15再次出现“Brave Search API [5]”。物理页11参考文献“[5] Brave Software. Brave Search API.”。编号5存在且与Brave Search API对应。工作表surface中的美元符号是记录形式，PDF印刷标记是[5]。告警不成立。结论REJECTED，final_action=null。
```

### C.198 review_item:P018_REV005（numeric_no_ref）

```
对象=review_item:P018_REV005，numeric_no_ref，surface=$[10]$，number=10。告警称正文数字引用[10]没有对应参考文献条目。PDF物理页9写“Meta SG [10] has mid-tier”。物理页11参考文献“[10] X. L. Dong. The journey to a knowledgeable assistant with retrieval-augmented generation (rag).”。编号10的条目存在。正文把[10]标在Meta SG之后，本条要核的是编号10是否缺失，不是重新判断历史关系目标是否匹配。编号条目存在，缺项告警不成立。结论REJECTED，final_action=null。
```

### C.199 review_item:P019_REV002（ref_entry_uncited）

```
对象=review_item:P019_REV002，ref_entry_uncited，列表位置1，Banerjee 2020。PDF物理页6表格写“KF + SIR (Banerjee and Baral, 2020)”。物理页9参考文献首条“Pratyay Banerjee and Chitta Baral. 2020. Knowledge fusion and semantic knowledge ranking for open domain question answering.”。正文作者Banerjee and Baral与该条一致。该条目已被引用，未引用告警不成立。结论REJECTED，final_action=null。
```

### C.200 review_item:P019_REV003（ref_entry_uncited）

```
对象=review_item:P019_REV003，ref_entry_uncited，列表位置2，Banerjee 2019。PDF物理页6表格写“Careful Selection (Banerjee et al., 2019)”。物理页9参考文献“Pratyay Banerjee, Kuntal Kumar Pal, Arindam Mitra, and Chitta Baral. 2019. Careful selection of knowledge to solve open book question answering.”。正文方法名Careful Selection与该条目标题一致。与位置1的Banerjee and Baral 2020不是同一条。该条目已被引用。结论REJECTED，final_action=null。
```

### C.201 review_item:P019_REV004（ref_entry_uncited）

```
对象=review_item:P019_REV004，ref_entry_uncited，列表位置19，Lan 2020。PDF物理页5表格写“Albert (Lan et al., 2020) (ensemble)”。物理页10参考文献“Zhenzhong Lan, Mingda Chen, Sebastian Goodman, Kevin Gimpel, Piyush Sharma, and Radu Soricut. 2020. Albert: A lite bert for self-supervised learning of language representations.”。正文Albert与该条目标题对应。列表位置19是抽取顺序中的位置，不是印刷编号；本篇参考文献为作者年格式。该条目已被引用。结论REJECTED，final_action=null。
```

### C.202 review_item:P019_REV005（ref_entry_uncited）

```
对象=review_item:P019_REV005，ref_entry_uncited，列表位置24，Ma 2019。PDF物理页5表格写“RoBERTa+HyKAS (Ma et al., 2019)”。物理页10参考文献“Kaixin Ma, Jonathan Francis, Quanyang Lu, Eric Nyberg, and Alessandro Oltramari. 2019. Towards generalizable neuro-symbolic systems for commonsense question answering.”。该页左栏另有一条2019年条目，作者不是Ma，不能混同。正文Ma et al. 2019对应该Ma条目，已被引用。结论REJECTED，final_action=null。
```

### C.203 review_item:P019_REV006（ref_entry_uncited）

```
对象=review_item:P019_REV006，ref_entry_uncited，列表位置25，Mihaylov 2018。该位置对应物理页10参考文献“Todor Mihaylov, Peter Clark, Tushar Khot, and Ashish Sabharwal. 2018. Can a suit of armor conduct electricity? a new dataset for open book question answering.”，共四位作者。PDF物理页2写“OpenBookQA (Mihaylov et al., 2018)”，物理页4再次写“OpenBookQA (Mihaylov et al., 2018)”。et al.形式对应多作者的OpenBookQA数据集论文，而不是两位作者的“Mihaylov and Frank, 2018”。因此位置25这篇实际被引用。不能因为另一篇Mihaylov 2018也被引用就合并判断，但本条自身有OpenBookQA引用依据。告警不成立。结论REJECTED，final_action=null。
```

### C.204 review_item:P019_REV007（ref_entry_uncited）

```
对象=review_item:P019_REV007，ref_entry_uncited，列表位置26，Mihaylov 2018。该位置对应物理页10参考文献“Todor Mihaylov and Anette Frank. 2018. Knowledgeable reader: Enhancing cloze-style reading comprehension with external commonsense knowledge.”。PDF物理页8写“works integrate structured knowledge (KGs) into LMs (Mihaylov and Frank, 2018; Lin et al., 2019; ...)”。作者写成Mihaylov and Frank，与这条两位作者文献一致，并区别于位置25的四作者OpenBookQA条目。位置26这篇也被正文引用。告警不成立。结论REJECTED，final_action=null。
```

### C.205 review_item:P019_REV008（ref_entry_uncited）

```
对象=review_item:P019_REV008，ref_entry_uncited，列表位置33，Ren 2020。该位置对应物理页11参考文献“Hongyu Ren, Weihua Hu, and Jure Leskovec. 2020. Query2box: Reasoning over knowledge graphs in vector space using box embeddings.”。PDF物理页1写“KGs are more suited for structured reasoning (Ren et al., 2020; Ren and Leskovec, 2020)”。Ren et al. 2020表示不止两位作者，对应三位作者的Query2box；同括号中的Ren and Leskovec 2020对应另一篇。位置33的Query2box由Ren et al. 2020引用。告警不成立。结论REJECTED，final_action=null。
```

### C.206 review_item:P019_REV009（ref_entry_uncited）

```
对象=review_item:P019_REV009，ref_entry_uncited，列表位置34，Ren 2020。该位置对应物理页11参考文献“Hongyu Ren and Jure Leskovec. 2020. Beta embeddings for multi-hop logical reasoning in knowledge graphs.”。PDF物理页1同一处写“(Ren et al., 2020; Ren and Leskovec, 2020)”。Ren and Leskovec 2020与这条两位作者的Beta embeddings一致。它与位置33的Query2box是不同作品，但两篇都在该正文括号中被引用。位置34已被引用。告警不成立。结论REJECTED，final_action=null。
```

### C.207 review_item:P019_REV010（ref_entry_uncited）

```
对象=review_item:P019_REV010，ref_entry_uncited，列表位置58，Zhu 2020。PDF物理页5表格写“RoBERTa+FreeLB (Zhu et al., 2020) (ensemble)”。物理页12参考文献“Chen Zhu, Yu Cheng, Zhe Gan, Siqi Sun, Thomas Goldstein, and Jingjing Liu. 2020. Freelb: Enhanced adversarial training for language understanding.”。正文FreeLB与该条目标题一致。列表位置58是参考文献抽取顺序，不是印刷编号。该条目已被引用。结论REJECTED，final_action=null。
```

### C.208 review_item:P019_REV011（author_year_no_ref）

```
对象=review_item:P019_REV011，author_year_no_ref，surname=ren，year=2020，候选为Query2box和Beta embeddings。PDF物理页1正文写“(Ren et al., 2020; Ren and Leskovec, 2020)”，两处都是文献引用。物理页11有两条Ren 2020：Ren, Hu, and Leskovec的Query2box，以及Ren and Leskovec的Beta embeddings。消歧依据是作者人数写法：Ren et al.对应三位作者的Query2box，Ren and Leskovec对应两位作者的Beta embeddings。两个候选在参考文献中都存在，并且正文分别用这两种作者形式引用。作者年缺项告警不成立。两篇都有对应条目，不存在无法消解到参考文献的情况。结论REJECTED，final_action=null。
```

### C.209 review_item:P019_REV012（author_year_no_ref）

```
对象=review_item:P019_REV012，author_year_no_ref，surname=bordes，year=2013。PDF物理页1写“noisy (Bordes et al., 2013; Guu et al., 2015)”，这是文献引用。参考文献跨页：物理页9末“Antoine Bordes, Nicolas Usunier, Alberto Garcia-Duran, Jason Weston, and Oksana Yakhnenko.”，物理页10首“2013. Translating embeddings for modeling multi-relational data.”。作者和年份分在两页，但合起来是同一条Bordes 2013。已查看跨页续行，不能因年份不在作者同一页就认定没有条目。正文引用存在对应参考文献。告警不成立。结论REJECTED，final_action=null。条目被拆成两个抽取块是抽取记录现象，正文和PDF参考文献本身仍能对应。
```

### C.210 review_item:P019_REV013（author_year_no_ref）

```
对象=review_item:P019_REV013，author_year_no_ref，surname=mihaylov，year=2018，候选为“Can a suit of armor conduct electricity?”和“Knowledgeable reader”。PDF物理页2和p.4写“OpenBookQA (Mihaylov et al., 2018)”，对应物理页10四作者条目“Can a suit of armor conduct electricity?”。物理页8写“(Mihaylov and Frank, 2018; ...)”，对应物理页10两位作者条目“Knowledgeable reader”。两篇候选都在参考文献中，并且正文分别引用。作者年缺项告警不成立。不能因匹配其中一篇而否定另一篇，这里两篇都已分别找到正文引用。结论REJECTED，final_action=null。
```

---

**PASS_READY_FOR_F**
