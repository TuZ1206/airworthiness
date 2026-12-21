# 第五阶段 · 本机导航与导师演示

本分支从 `8fe1893` 建立。沿用原目录、文号、术语、阅读器、效力标记和审批台账。演示默认不联网，不需要账号，新功能只通过本机回环地址访问。GitHub Pages 继续使用原有静态检索。

## 一次五分钟的演示

在仓库目录使用 PowerShell 运行以下命令。第一次建立索引需稍等，系统会校验空白审核包并打开演示页。在原窗口按 Ctrl+C，或在新窗口执行带 `-Stop` 的命令停止该服务。

```powershell
.\start-phase5.ps1
# 演示结束后
.\start-phase5.ps1 -Stop
```

- **第 1 分钟**　打开[现场试问](http://127.0.0.1:5000/mentor-demo)。九章共有 189 条来源登记，171 条有正文，161 条在台账中有效且有正文。当前 160 条纳入导航，另 1 条识别受限。重复登记不等于不同文件。正式通过的来源仍为 0 条。
- **第 2 分钟**　点“材料”，检查预填问题，手动点“查找资料”。在第三章打开 [CCAR-25-R4 第 25.613 条](http://127.0.0.1:5000/chapters/ch03?source=CH03-S001#reading-clause-25-613)，检查逐字摘录、来源编号和审核状态，再看 [PDF 第 148 页](http://127.0.0.1:5000/api/documents/CH03-S001/original#page=148)。页码按阅读器物理页计算。
- **第 3 分钟**　换成“工艺”与“疲劳”。同一份文件分别指向第四章第 25.605 条、第八章第 25.571 条，对应物理第 146、140 页。最后试旧版 AP-21-AA-2023-11R1，观察无推荐提示，再用资料目录查询现行登记 AP-21-11R2。
- **第 4 分钟**　进入[审核工作台](http://127.0.0.1:5000/review-workbench)，查看第一章 17 项以及全部 146 处引用。切换第八章的“识别受限”，演示为何有原件也未必能引用识别值。意见先导出，换浏览器、换版本或覆盖前先备份。示范时不要冒用真实专家身份。
- **第 5 分钟**　展示[固定题结果](phase5-evaluation.md)及[独立补充题](phase5-holdout.md)，说明同一题库调试会高估陌生问题的命中率。请导师确定专业审核人的资质和签审方式，挑选下一轮真实使用场景。

本机浏览器可打印演示页，共两页。链接只在本机服务启动时有效。核对 PDF 需要原电脑的已验证原件缓存，其他电脑从 Git 克隆后不会自动获得原件。

## 审核与下一次评测

按[复核说明](phase5-review.md)办理。首章的 7 份来源、5 个节点、4 条关系、整图共 17 项均待签。工作台与表格收集复核建议，不能直接改正式台账。第二至九章的 111 处候选中，93 处能读出页标，其中 87 处在本机已验证 PDF 的对应页再次匹配短引，6 处缺本机原件。另有 16 处已定位段落但缺页标、2 处为网页正文。其余 22 处缺口不得用近似段落填补。第一章正式签审、核对依赖及完整图通过后，才逐批办理其他章节签审。

固定题采用 [40 道工程样题](../data/navigation-evaluation.json)，前十道待项目负责人核对。建议让学生、教师和工程人员分别提供原话，另请专业人员独立写出可接受的版本、条款、页码或拒绝理由。保留多种有效定位，测试前冻结新题，不要将姓名、单位、项目代号和内部原文放进问题。首次独立补充题中，计划维修、设计供应商及 DTI 三题未达标，后续应优先核查跨文件排序、长题名定位和缩写匹配。

给导师的联络草稿可直接改写。

> 老师您好，适航资源馆已经可以从中文问题定位九章资料中的原文。想用五分钟演示材料设计值、制造方法和旧版拦截三个例子，并请您指导第一章的专业审核。试点共 17 项，需要核对法规版本、节点、关系方向和原文依据。您方便推荐一位熟悉适航审定或复合材料符合性验证的老师或工程师，并确定一次演示时间吗？

## 离线复现与实测范围

```powershell
.\start-phase5.ps1 -PrepareOnly -Evaluate
.\.venv\Scripts\python.exe -X utf8 scripts/check_review_pages.py
.\.venv\Scripts\python.exe -X utf8 scripts/check_knowledge_review.py ch01
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
```

评测输出在 `.cache/phase5/`，包括整句字面搜索、本机导航、模拟接口、逐题推荐、本机阅读链接与可用 PDF 检查。原件页码报告在 `.cache/review-phase5/pages.md`。程序优先使用项目虚拟环境。浏览器测试另外需要 Node、Playwright 及 Edge，先启动本机演示再运行。

```powershell
node tests/mentor_browser.cjs .cache/phase5/browser msedge
node tests/navigation_browser.cjs msedge
node tests/review_workbench_browser.cjs http://127.0.0.1:5000/review-workbench .cache/phase5/browser msedge
```

[技术选型报告](phase5-integration.md)包含复现实验的命令与版本。SQLite 和隔离 Neo4j 使用同一小型合成图。Dify 仅做接口模拟，尚无真实召回数据。暂时保留 SQLite，不向正式知识库写入待审材料。

## 模型接入边界

- 本机接口 `POST /api/navigation` 接受 `question` 和可选布尔值 `allow_external`，默认关闭外发。只返回最多三份阅读候选，含文号、章节、效力、审核状态、推荐原因、原文位置和可用原件链接。禁止拼接外部返回的链接、法规条文或结论。资料或台账变动后应停止并重新启动。
- `-Mode mock` 模拟结构化返回，全程离线。真实接口按 [DeepSeek JSON 输出说明](https://api-docs.deepseek.com/zh-cn/guides/json_mode/) 使用 `deepseek-flash`，只允许返回预设意图和公开词表内的词。本机先检查指定文号及效力，再向模型发送经逐题允许的问题及公开词表。禁止上传受控标准、内部文件和审核人信息。敏感词检查无法识别所有敏感信息，使用者需先确认输入内容可外发。
- 在 [DeepSeek 控制台](https://platform.deepseek.com/) 撤销旧密钥、检查用量并设置预算，同时修改原 Neo4j 密码、检查访问记录。完成轮换后才配置进程变量 `AIRWORTHINESS_DEEPSEEK_KEY`、`AIRWORTHINESS_KEYS_ROTATED=1` 和正整数 `AIRWORTHINESS_NAV_MAX_CALLS`，再运行 `.\start-phase5.ps1 -Mode deepseek`。避免明文命令历史、配置文件、聊天和 Git。不要给演示程序任何生产数据库凭据。
- 每个进程最多 1000 次、每分钟最多 10 次。重启会重置进程计数，实际费用以平台额度为准。超时、拒绝服务、余额不足、格式异常或未授权都保留本机检索。仅在固定题全部获准外发后，才可单独使用 `scripts/evaluate_navigation.py --allow-live-benchmark`，它会产生费用，需要另设进程变量 `AIRWORTHINESS_NAV_MODE=deepseek`。报告单独记录实际接口和本机回退次数。
- 当前没有专业问答、外网模型服务或正式数据库切换。审阅意见、实验配置与凭据不随静态站发布。
