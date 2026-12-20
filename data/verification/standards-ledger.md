# 13 项标准的获取与核对记录

2026-12-20 核对了 18 条章节登记。12 项标准有同号同年的官方专属记录，另 1 项尚未确认身份。已取得 HB 8605-2021 的一份 25 页原件，供六章在本地复核。其余 12 项未取得可核对的完整文件。公开资源馆保留全部 18 条登记，均只作导航，不计入可读正文，不据此批准技术结论。

## 六章共用的行业标准

[HB 8605-2021《飞机复合材料结构适航符合性验证通用要求》](https://std.samr.gov.cn/hb/search/stdHBDetailedCNF?id=09C9A09DA897FC93E06397BE0A0A1DFC) 在官方详情页登记为现行，2021-07-01 实施。已从[行业标准备案平台](https://hbba.sacinfo.org.cn/portal/online/82361f287d72e00dbf1f887ecda48945e21d2b7e7663bb5bcd4c0d7c97276027)的“下载标准”链接取得原件。核对了封面、目录、范围和表内列出的定位页，尚未逐字校对其余各页，也未完成专业适用性审核。

| 来源编号 | 核对主题 | 候选位置 | PDF 页 | 印刷页 |
| --- | --- | --- | --- | --- |
| CH01-S020 | 法规体系与适用范围 | 第1节、附录A表A.1 | 5、21 | 1、17 |
| CH03-S006 | 环境影响与材料设计值 | 第4.5、4.7节 | 8 | 4 |
| CH04-S007 | 材料工艺控制与制造实施 | 第4.2、4.3节 | 7 | 3 |
| CH07-S003 | 积木式方法及两幅试验示意图 | 第5.3节及图1、图2 | 9、10 | 5、6 |
| CH08-S002 | 疲劳与损伤容限的评定 | 第6.1、6.3、6.4节 | 11、16 | 7、12 |
| CH09-S006 | 试验数量与材料工艺变异性 | 第5.3节b项第1、2目和第5.5节 | 9、10、11 | 5、6、7 |

原件共 417,057 字节，SHA-256 为 `ba374908a80f7dfdf01d40aba3ae16d500a82f9c415416a512dc63abd4f3e9c5`。本地副本位于 `.cache/controlled-standards/HB-8605-2021.pdf`，仓库和发布包均不包含该文件。可运行 `python scripts/check_standard_original.py` 校验副本，或传入从官方入口取得的 PDF 路径。若哈希不符，请核实版本、勘误及文件变更后另行登记。

第四章节点 CH04-N007 已与来源 CH04-S007 统一题名。表 A.1 属于资料性附录，使用前还需逐项核对规章版本。第 5.3 节图示和第 5.5 节不直接给出本项目的样本量或试验方案。

## 尚未取得的 12 项标准

七项国标逐项打开了下载页面，均需人工完成验证码，未继续提交。2018 版 GB/T 36439 和 GB/T 1446 可进入预览界面，其余五项的预览也进入验证页。四项国标显示采标版权限制，没有尝试下载受限文本。下表中的“验证”表示需在平台完成验证，“授权”表示应通过获准使用的馆藏或正式出版物核对。

| 来源 | 标准及状态页 | 状态与实施日 | 获取渠道 | 核对事项 |
| --- | --- | --- | --- | --- |
| CH04-S010 | [HB 7736-2004](https://std.samr.gov.cn/search/stdPage?q=HB%207736%202004&tid=) | 身份待核 | 回查原稿与分册号 | 原稿题名《飞机复合材料构件制造工艺质量控制要求》与编号未能配对。请对照原稿参考文献及标准封面核查分册号、年份与题名，暂不补发布日期或判断效力。 |
| CH04-S008 | [GB/T 36439-2018](https://std.samr.gov.cn/gb/search/gbDetailed?id=71F772D82E8BD3A7E05397BE0A0AB82A) 无损检测 航空无损检测人员资格鉴定与认证 | 现行 · 2019-02-01 | [验证](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=B0C67B9A6B3EBD006E8A85A68E13765D) | 2018版于2019-02-01实施。2027-02-01前后复核2026版替代关系，核对人员资格与过渡安排。 |
| CH04-S011 | [GB/T 36439-2026](https://std.samr.gov.cn/gb/search/gbDetailed?id=55B3892F9607336AE06397BE0A0A4BF9) 无损检测 航空无损检测人员资格鉴定与认证 | 即将实施 · 2027-02-01 | [验证](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=FD9B53489C6116CC5A8BE413CB863C71) | 2026版已发布，计划于2027-02-01全部代替2018版。实施日前不作现行依据，届时复核官方状态和过渡安排。 |
| CH09-S007 | [GB/T 1446-2005](https://std.samr.gov.cn/gb/search/gbDetailed?id=02ylPFn9UOs%3D&mode=p) 纤维增强塑料性能试验方法总则 | 现行 · 2005-12-01 | [验证](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=C516406CCEE2616623D857EC42848BAD) | 核对试样制备、调节环境及报告要求。 |
| CH09-S008 | [GB/T 1447-2005](https://std.samr.gov.cn/gb/search/gbDetailed?id=96t08JShETQ%3D&mode=p) 纤维增强塑料拉伸性能试验方法 | 现行 · 2005-12-01 | [授权](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=6856A2CAA76987D8EF07C010401CD8B8) | 核对拉伸试样与计算方法。 |
| CH09-S009 | [GB/T 1448-2005](https://std.samr.gov.cn/gb/search/gbDetailed?id=71F772D76837D3A7E05397BE0A0AB82A) 纤维增强塑料压缩性能试验方法 | 现行 · 2005-12-01 | [验证](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=DF53B47F8F8BE1F9F29CDA44F2BB6BF7) | 核对压缩试验条件与失效模式。 |
| CH09-S010 | [GB/T 1449-2005](https://std.samr.gov.cn/gb/search/gbDetailed?id=71F772D76A50D3A7E05397BE0A0AB82A) 纤维增强塑料弯曲性能试验方法 | 现行 · 2005-12-01 | [授权](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=B368D711A6933BB9AAEDDD09D04A1DD4) | 核对弯曲试验条件与计算方法。 |
| CH09-S011 | [GB/T 35465.2-2017](https://std.samr.gov.cn/gb/search/gbDetailed?id=71F772D82898D3A7E05397BE0A0AB82A) 聚合物基复合材料疲劳性能测试方法 第2部分：线性或线性化应力寿命（S-N）和应变寿命（ε-N）疲劳数据的统计分析 | 现行 · 2018-11-01 | [验证](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=F87F8751778BE92632B486593D91E5C1&refer=outter) | 核对疲劳统计模型适用范围及公式上下标。 |
| CH09-S012 | [GB/T 3362-2017](https://std.samr.gov.cn/gb/search/gbDetailed?id=NFfl7tFizAE%3D&mode=p) 碳纤维复丝拉伸性能试验方法 | 现行 · 2018-09-01 | [验证](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=54B16FC0761DAFF523E8E5290B61555B) | 本体于2018-09-01实施。第1号修改单于2020-03-06发布、2021-02-01实施。须分别查验文件及适用条款，尚未确定平台文件是否为合并文本。 |
| CH09-S013 | [GB/T 4883-2008](https://std.samr.gov.cn/gb/search/gbDetailed?id=xe1pIAJCf2A%3D&mode=p) 数据的统计处理和解释 正态样本离群值的判断和处理 | 现行 · 2009-01-01 | [验证](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=C2966D04269D7A4E9E8082F632BA81DD) | 核对离群值判断方法和适用样本条件，不凭题名推断阈值。 |
| CH09-S014 | [GB/T 4882-2001](https://std.samr.gov.cn/gb/search/gbDetailed?id=DmMQ3gJ4qKU%3D&mode=p) 数据的统计处理和解释 正态性检验 | 现行 · 2001-09-01 | [授权](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=55264A621099714C39AE824C295F3FB8) | 核对正态性检验的方法与判据。 |
| CH09-S015 | [GB/T 3359-2009](https://std.samr.gov.cn/gb/search/gbDetailed?id=71F772D7F18CD3A7E05397BE0A0AB82A) 数据的统计处理和解释 统计容忍区间的确定 | 现行 · 2009-12-01 | [授权](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=74DD0ABBB390FC4439060182BE054E95) | 核对统计容忍区间的假设及参数表。 |

## 版本及修订记录

- [GB/T 36439-2026](https://std.samr.gov.cn/gb/search/gbDetailed?id=55B3892F9607336AE06397BE0A0A4BF9) 的旧地址返回系统提示页。已从规范地址重新采集题名、状态、发布日期、实施日和替代对象，保留[旧记录](CH04-S011-superseded.json)。2018 版和 2026 版仍分开登记，后者保持未确认现行的标记，实施日到达后再核对。
- [GB/T 3362-2017 本体](https://std.samr.gov.cn/gb/search/gbDetailed?id=NFfl7tFizAE%3D&mode=p)与[第 1 号修改单](https://std.samr.gov.cn/gb/search/gbDetailedCNF?id=E116673EA561A3B7E05397BE0A0AC6BF)分开登记。[公开通知第 174 项](https://openstd.samr.gov.cn/bzgk/std/nd?no=921)确认有修改单可查阅。未取得两件原始文件，不推定下载入口已将修改内容并入本体。
- HB 7736-2004 按原稿编号和年份检索返回 0 条。该结果不能证明标准不存在，保留 CH04-S010 的未确认状态和缺失日期提示，不以相近编号补写。

本次[结构化核验记录](standards-review.json)保留了渠道、版本、逐条定位与下一步。页面仅在来源编号、版本号和官方地址均匹配时使用这些说明。[2026-10-13 的访问记录](standards-access.json)留作历史对照。
