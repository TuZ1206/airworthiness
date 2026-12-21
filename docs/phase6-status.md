# 第六阶段交付说明

2026-12-21　｜　供内部研究、定位和复核使用

## 可以开始的工作

启动本机服务后进入[导师演示](http://127.0.0.1:5000/mentor-demo)，从前三个示例返回条款和官方原件，再用旧版问题演示停止推荐。请导师确认第一章审核要求、审核人和实际应用范围。在[九章工作台](http://127.0.0.1:5000/review-workbench)记录意见，交给专业人员核对适用性并逐项签审。意见文件只在本机保留。

- [第一章及其余八章预审](phase6-review.md)覆盖 17 个签审对象、13 处试点引用和 133 处其余引用。第一章 12 处直达原文，1 处仅导航，批准 0/17。其余八章 111 处候选，14 处缺公开正文、2 处受限扫描、6 处需收窄主张或更换依据。第二、六章共 34 处已核到原文。候选和替代方案均待复核。
- [原件比对与标准登记](phase6_sources/README.md)覆盖 24 份去重正文、13 项标准。原始台账中 363 个物理页有 236 页做过不同深度的图像核对，127 页仅有自动记录。重点看 CH08-S007 第 10 页的指数、CH05-S013 历史表格的例外单元格和 CH02-S030 第 55 页缺失的求和符号。不得用提取文字直接计算或判断适用性。
- 132 个术语中，68 个保留直接定位，另有 34 个可返回相关语境。相关段落不等同于术语定义。25 个需核原件，另 5 个缺少足够语义依据。正文或锚点不匹配时取消补充入口。
- 第一章链接统一用 `#reading-`，兼容已分发的条款与段落链接。浏览器实测桌面和手机宽度、两种哈希格式、动态和静态站，共 96 次点击，校验可见短引和废止状态提示。

## 导航验收

|题集|前三位正确定位|反例误荐|用途|
|---|---:|---:|---|
|固定题|30/30|0/10|回归，不能代表真实模型|
|原补充题|7/7|0/3|计划维修、设计供应商和 DTI 纳入回归|
|[独立首测](phase6-acceptance-first.md)|22/30|5/10|未达到 27/30 和零误荐的目标|
|[拦截后同题复测](phase6-acceptance-retest.md)|22/30|0/10|拦截项目私有数据、代签、具体放行、私人信息和无条件决策请求|
|[检索优化后同题复测](phase6-acceptance-optimized.md)|29/30|0/10|计入短语稀有程度、缩写上下文、日期条件和连续短引。文号缺少版本时仍不自动选择版本|

首批题之后，再由独立出题方基于九章原文提供 30 道定位和 10 道反例。检索代码冻结于 `0c10b4c`。第二批题的 SHA-256 为 `69bf1a8a2b4a8664ededac3d85b977f218cfc9133a51211f6a7573631747cbe8`。首测定位 27/30，4/10 反例误荐，**独立验收未通过**。三个错位点涉及租赁机库、CTSO 偏离审批与供应商责任。误荐涉及航班实时数据、试件个案、保密配方和非公开项目资料。新增独立于检索排序的个案拦截后，同题复测定位 27/30，误荐 0/10，核对 58 个站内链接及 27 个不同 PDF 地址，失效 0 个。此次复测不能计作新的独立通过记录。

三轮开发题的初测记录为[第一组](phase6-initial.md)、[第二组](phase6-initial-detailed.md)、[第三组](phase6-initial-abbreviations.md)。开发题与验收题均由智能体拟定。上述首测中未命中的 8 题涉及相邻段落、短引截断、多缩写、版本缺省和日期条件。必须保留首测结果，再收集由实际读者独立提出、事先未用于调试的新题，按同一规则验收。任何一道反例出现推荐均算误荐。

## 复跑与发布

在仓库根目录安装项目依赖。执行浏览器测试还需要安装 Playwright，设置 NODE_PATH 并安装对应浏览器。Windows 可在浏览器命令后追加 `--channel msedge`。原件离线核对方法见上方两份分项说明。

```powershell
.\start-phase5.ps1 -PrepareOnly
python -m unittest discover -s tests -v
python scripts/check_reader_browser.py --review-links
python -m airworthiness.static_export --root . --output _site --base-path /airworthiness
python -m airworthiness.release --site _site
python scripts/check_reader_browser.py --review-links --site _site
python scripts/evaluate_navigation.py
python scripts/evaluate_navigation.py --holdout
python scripts/evaluate_navigation.py --acceptance --output .cache/phase6/latest
```

准备新的独立题时，沿用 30 道定位和 10 道拒答的题库格式，把未参与调试的题单放在本机 `.cache/phase6/fresh-blind.json`。冻结检索代码后运行 `python scripts/evaluate_navigation.py --blind --output .cache/phase6/improved`。脚本核对往期题目的归一化文本、记录题库指纹，禁止外发。改写重复题仍需出题人把关。原始题单和结果保留在本机，避免污染后续测试。复测可另存至 `.cache/phase6/privacy`，本机汇报页面只在两次题库指纹相同时并列显示。

保留首次评测记录，复跑请另指定输出目录。验收未通过时评测命令会返回非零退出码。本机演示仅展示资料指纹匹配的报告，读取固定题和原补充题的默认输出。优化后复测和新题结果在 `.cache/phase6/improved`。首次验收及拦截后复测分别保存在 `.cache/phase6/verified` 和 `.cache/phase6/postguard`。没有这些本机结果时不显示相应行。

GitHub 两个平台均需通过自动测试，Linux 还会在应用、无原件静态站和含原件的发布包上实际点击引用。第六阶段分支只验证构建，禁止发布。本机模型接口、个人意见、凭据和实验数据库不导出到静态站点。旧凭据失效需由账户持有人核实，完成前不使用真实模型。正式应用还需通过新的独立评测、第一章完整专业签审和导师确认。
