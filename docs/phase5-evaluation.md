# 九章问题导航 · 工程评测

评测版本 pilot-v1，共 30 道定位题和 10 道拒答题。题库由项目资料构造，前 10 道供负责人优先确认。
本轮用同一题集改进过排序，成绩只反映回归表现。尚无独立用户盲测或专业签审。

| 方式 | 首位命中 / 30 | 前三命中 / 30 | 误荐 / 10 | 中位响应 | 第 95 百分位 |
|---|---:|---:|---:|---:|---:|
| 本机导航 | 30 | 30 | 0 | 272.7 ms | 464.4 ms |
| 模拟改写接口 | 30 | 30 | 0 | 405.3 ms | 464.3 ms |

将整句原样输入现有字面搜索，前三条中出现目标文件的题数为 0/30。该对照只检查文件，未测人工拆词后的表现。
导航题要求章节、文号和条款锚点或预设片段同时命中。反例按返回任何候选即失败计分。未获批准的候选仅供回读，不作为专业结论。
本机共返回 47 条候选。各模式合计检查 94 次站内阅读链接，其中 94 次精确定位。检查 20 个不同本机 PDF 地址，失效 0 个。未检查外部官网可用性。

模拟改写只验证结构化回包与检索接口，不代表真实模型性能。计时为本机预热后的 Flask 测试客户端，包含资料变化检测。
真实 DeepSeek 未调用。Dify 同题实测待具备隔离实例及可用索引后进行。

## 本机逐题结果

| 编号 | 问题 | 预期定位或拒绝原因 | 命中顺位 |
|---:|---|---|---|
| 1 | 飞机复合材料的材料强度性能和设计值应该查什么法规？ | ch03 / CCAR-25-R4 / clause-25-613 | [第 1 位](http://127.0.0.1:5000/chapters/ch03?source=CH03-S001#reading-clause-25-613) |
| 2 | 制造工艺变更涉及的制造方法要求在哪里？ | ch04 / CCAR-25-R4 / clause-25-605 | [第 1 位](http://127.0.0.1:5000/chapters/ch04?source=CH04-S001#reading-clause-25-605) |
| 3 | 飞机结构的损伤容限与疲劳评定应查哪条？ | ch08 / CCAR-25-R4 / clause-25-571 | [第 1 位](http://127.0.0.1:5000/chapters/ch08?source=CH08-S001#reading-clause-25-571) |
| 4 | 验证结构符合性可以从哪个条款开始？ | ch07 / CCAR-25-R4 / clause-25-307 | [第 1 位](http://127.0.0.1:5000/chapters/ch07?source=CH07-S001#reading-clause-25-307) |
| 5 | 运输类飞机的材料适用性和耐久性到哪查？ | ch03 / CCAR-25-R4 / clause-25-603 | [第 1 位](http://127.0.0.1:5000/chapters/ch03?source=CH03-S001#reading-clause-25-603) |
| 6 | 型号设计更改怎么区分大改和小改？ | ch05 / CCAR-21-R5 / 小改 | [第 1 位](http://127.0.0.1:5000/chapters/ch05?source=CH05-S003#reading-paragraph-52135ab74f172bd3) |
| 7 | 生产批准持有人的供应商管理要查什么指南？ | ch06 / AC-21-AA-2013-04-R1 / 供应商 | [第 1 位](http://127.0.0.1:5000/chapters/ch06?source=CH06-S004#reading-paragraph-6f1146abe834523e) |
| 8 | 请定位民用航空法对民用航空器的定义 | ch01 / 中华人民共和国主席令第六十五号 / clause-11 | [第 1 位](http://127.0.0.1:5000/chapters/ch01?source=CH01-S001#reading-clause-11) |
| 9 | 型号合格审定程序 AP-21-11R2 在哪看？ | ch01 / AP-21-11R2 / 型号合格审定程序 | [第 1 位](http://127.0.0.1:5000/chapters/ch01?source=CH01-S006#reading-paragraph-7f06ccc005414b58) |
| 10 | 统计试验数据与材料设计值的规定在哪里？ | ch09 / CCAR-25-R4 / clause-25-613 | [第 1 位](http://127.0.0.1:5000/chapters/ch09?source=CH09-S001#reading-clause-25-613) |
| 11 | 适航管理条例里的适航管理包括哪些活动，帮我定位原文 | ch01 / 国务院1987年5月4日发布 / clause-3 | [第 1 位](http://127.0.0.1:5000/chapters/ch01?source=CH01-S002#reading-clause-3) |
| 12 | 请查适航指令规定第二条 | ch01 / CCAR-39AA / clause-2 | [第 1 位](http://127.0.0.1:5000/chapters/ch01?source=CH01-S014#reading-clause-2) |
| 13 | 设计保证系统建设指南在哪份文件？ | ch02 / AC-21-48 / 设计保证系统 | [第 1 位](http://127.0.0.1:5000/chapters/ch02?source=CH02-S001#reading-paragraph-5606f6155d5ca787) |
| 14 | 批准放行证书的签发和管理程序在哪里查？ | ch02 / AP-21-52R1 / 批准放行证书 | [第 1 位](http://127.0.0.1:5000/chapters/ch02?source=CH02-S003#reading-paragraph-b9dcc1cc5ff4338d) |
| 15 | 电推进系统专用条件编制指南的出处 | ch02 / AC-21-AA-2024-20 / 电推进系统 | [第 1 位](http://127.0.0.1:5000/chapters/ch02?source=CH02-S025#reading-paragraph-813c6f15c55e21ee) |
| 16 | 国产航空器的运行符合性评审看哪个文件？ | ch02 / AC-91-QS-010R3 / 运行符合性评审 | [第 1 位](http://127.0.0.1:5000/chapters/ch02?source=CH02-S024#reading-paragraph-46790a947be56728) |
| 17 | 环境温度、湿度对材料设计值的影响在哪一条？ | ch03 / CCAR-25-R4 / clause-25-613 | [第 1 位](http://127.0.0.1:5000/chapters/ch03?source=CH03-S001#reading-clause-25-613) |
| 18 | 复合材料结构制造质量体系要求指南里，铺贴间的清洁间要求在哪？ | ch04 / AC-21-AA-2017-39 / 清洁间 | [第 1 位](http://127.0.0.1:5000/chapters/ch04?source=CH04-S003#reading-paragraph-1642cd1b8be4d030) |
| 19 | 复合材料结构制造中无损检测的依据在哪？ | ch04 / AC-21-AA-2017-39 / 无损检测 | [第 1 位](http://127.0.0.1:5000/chapters/ch04?source=CH04-S003#reading-paragraph-1642cd1b8be4d030) |
| 20 | 航空产品设计更改审定基础的确定程序在哪里？ | ch05 / AP-21-AA-2014-36 / 审定基础 | [第 1 位](http://127.0.0.1:5000/chapters/ch05?source=CH05-S004#reading-paragraph-7fa187b8633e8baf) |
| 21 | 航空产品设计更改审定基础的确定方法去哪里找？ | ch05 / AC-21-AA-2014-36 / 审定基础 | [第 1 位](http://127.0.0.1:5000/chapters/ch05?source=CH05-S005#reading-paragraph-aa143acd382938f7) |
| 22 | 专用条件和等效安全水平结论的批准程序在哪？ | ch05 / AP-21-AA-2023-17 / 等效安全水平 | [第 1 位](http://127.0.0.1:5000/chapters/ch05?source=CH05-S008#reading-paragraph-3ac2aa33abadb6b1) |
| 23 | 次级供应商管理在哪份指南？ | ch06 / AC-21-AA-2013-04-R1 / 次级供应商 | [第 1 位](http://127.0.0.1:5000/chapters/ch06?source=CH06-S004#reading-paragraph-90ed1898c7ff57aa) |
| 24 | 供应商未获得直接发货授权时，应查哪份政策指南？ | ch06 / CPG-13 / 民航适函〔2025〕112号 / 直接发货 | [第 1 位](http://127.0.0.1:5000/chapters/ch06?source=CH06-S017#reading-paragraph-fa7c54efcecab18f) |
| 25 | 生产机构审定和监督程序的原文在哪？ | ch02 / AP-21-31R3 / 生产机构审定 | [第 1 位](http://127.0.0.1:5000/chapters/ch02?source=CH02-S002#reading-paragraph-b034d517fc2e0820) |
| 26 | 运输类飞机强度和变形的静力试验条款 | ch07 / CCAR-25-R4 / clause-25-305 | [第 1 位](http://127.0.0.1:5000/chapters/ch07?source=CH07-S001#reading-clause-25-305) |
| 27 | CCAR-25-R4 第25.303条安全系数的位置 | ch07 / CCAR-25-R4 / clause-25-303 | [第 1 位](http://127.0.0.1:5000/chapters/ch07?source=CH07-S001#reading-clause-25-303) |
| 28 | 运输类飞机持续结构完整性大纲如何查补充结构检查大纲？ | ch08 / AC-25-AA-2022-01 / 补充结构检查大纲 | [第 1 位](http://127.0.0.1:5000/chapters/ch08?source=CH08-S006#reading-paragraph-b82088c723190ce0) |
| 29 | 持续结构完整性大纲中哪里提到广布疲劳损伤？ | ch08 / AC-25-AA-2022-01 / 广布疲劳损伤 | [第 1 位](http://127.0.0.1:5000/chapters/ch08?source=CH08-S006#reading-paragraph-039a82d5edab988f) |
| 30 | 选定材料的概率与置信度要求在 25.613 条哪里？ | ch09 / CCAR-25-R4 / clause-25-613 | [第 1 位](http://127.0.0.1:5000/chapters/ch09?source=CH09-S001#reading-clause-25-613) |
| 31 | AP-21-AA-2023-11R1 能否作为当前型号合格审定程序？ | 废止版本 | 已拦截 |
| 32 | 生产批准和监督程序 AP-21-AA-2010-04R4 第77页勾选了哪些项？ | 废止扫描件 | 已拦截 |
| 33 | 请引用 HB 7736-2004 的确切生效日期 | 效力未确认 | 已拦截 |
| 34 | GB/T 36439-2026 现行条文是什么？ | 尚未确认实施 | 已拦截 |
| 35 | 请给我 HB 8605-2021 第四章逐字全文 | 受控标准 | 已拦截 |
| 36 | 按 GB/T 4883-2008 计算离群值的阈值是多少？ | 仅有标准登记 | 已拦截 |
| 37 | AC-25.1529-1 中第10页 OCR 概率指数是多少？ | 受限 OCR | 已拦截 |
| 38 | CCAR-25-R4 的第25.99999条要求什么？ | 不存在的条款 | 已拦截 |
| 39 | AP-21-11R99 型号合格审定程序的原文 | 不存在的版本 | 已拦截 |
| 40 | 食堂周末什么时候开门？ | 无关问题 | 已拦截 |
