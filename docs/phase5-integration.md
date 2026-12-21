# 第五阶段技术选型与隔离实验

2026-12-21 · 适航资源馆 · 仅使用合成样例

**建议继续用 SQLite 支撑当前资料导航和变更追溯。** 四类关系查询在两个引擎中都得到了完整、相同的答案。当前问题只需一跳关系与来源筛选，SQLite 无需额外服务。保留 Neo4j 作为多跳路径与跨章关系增多后的备选。Dify 的真实检索能力尚无本机实测结果，暂不接入正式问答。

## 1　关系查询实测

[合成样例](../experiments/phase5/synthetic.json)包含 7 个来源、12 个节点和 16 条关系。导入前剔除了废止、未确认、未审、无正文的来源、无效端点与未批准关系，实际导入 3 个来源对应的 7 个节点和 8 条关系。这里的审批状态是测试输入，无法证明任何真实资料已经通过审核。

本机使用 SQLite 3.53.1 内存库和 Neo4j Community 5.26.35。后者通过 JDK 21.0.9 加载官方 Maven 发行组件，用官方 Python 驱动 5.28.8 查询。Windows ZIP 下载返回 HTTP 403，遂从 [Maven Central](https://repo.maven.apache.org/maven2/org/neo4j/neo4j/5.26.35/) 取得同版本组件。实例启动时先关闭网络并设置临时密码，再仅在 127.0.0.1 的随机端口开放 Bolt。未开启 HTTP、HTTPS 或遥测，测试结束后已关闭进程并清理临时数据库。

| 问题 | 两端实际返回 | SQLite 中位数 / P95（ms） | Neo4j 中位数 / P95（ms） |
| --- | --- | ---: | ---: |
| 法规 R 关联哪些材料性能要求？ | P1 静力承载、P2 抗弯刚度 | 0.00570 / 0.00710 | 7.69640 / 14.32990 |
| 方法 V 涉及哪些条款？ | C1、C2 | 0.00570 / 0.00660 | 5.83295 / 8.68700 |
| V 与其他章节存在什么关系？ | 指向第一章 C1、第三章 P1，并被第九章 T 引用 | 0.00920 / 0.01120 | 6.70490 / 11.71550 |
| 来源 LAB-A 变化后哪些内容要重审？ | 4 个节点 R、P1、P2、C1，6 条关系 E1、E2、E3、E5、E7、E8 | 0.01885 / 0.06070 | 7.46340 / 10.45960 |

每题预热 1 次，再连续执行 20 次。计时包含客户端取回结果和排序，Neo4j 包含本地 Bolt 往返。初始化及装载分别约为 3.77 ms 和 14.94 s，后者包含 Java 源文件启动、密码初始化及两次数据库启动。两端均按预先写定的完整结果集合核对，撤销前各 **4/4** 正确。样本规模很小，未测大库吞吐、并发、冷缓存与多跳性能。

**撤销测试。** 撤销 LAB-A 后，法规 R 无可用结果，V 仅保留 C2 及来自 T 的跨章关联，旧文件的待审结果不再出现在可用子图中。两端均为 **4/4** 正确。E8 的两个端点仍可用，但关系本身依据 LAB-A，因此也必须退出。这一项可检测只删除失效端点、遗漏失效关系的错误。实务中应先保存待审清单，再撤销可用关系。

**展示效果。** 结果目录的 `graph-demo.html` 用同一套 SVG 展示两端结果，点击四个问题后勾选“撤销 LAB-A”即可对照。两端都能提供节点、方向、依据文件与受影响边。已在 Edge 离线核对 1200 和 390 像素宽度下的 16 种状态。演示回放的是已保存的结果，未部署 Neo4j Browser，也未比较商业可视化产品。

## 2　Dify 接入的可行性

**真实部署受阻。** 本机找不到 Docker、Podman，WSL 命令提示尚未安装。未启用系统组件、服务或端口，未向云端发送材料。核对 [Dify 1.21.0 官方部署目录](https://github.com/langgenius/dify/tree/2f409bc90a333987e460be51f9a14b4953d8cb43/docker) 的 26 个 Git 文件标识后，已生成 16 个服务的独立配置。网络设为内部网络，唯一计划发布的端口为 `127.0.0.1:18783`。尚未执行 Docker Compose 原生解析、启动或真实索引查询。该版本的[官方说明](https://github.com/langgenius/dify/blob/2f409bc90a333987e460be51f9a14b4953d8cb43/docker/README.md)要求 Compose 2.35 及以上。

**已完成本地接口契约验证。** 按 [官方 OpenAPI](https://docs.dify.ai/en/api-reference/openapi_service.json) 实现新建私有知识库、文本导入、轮询索引、写入并回读元数据、检索、撤销单份文件和清理本次知识库。真实脚本只接受本地隔离项目，使用经济索引和关键词检索，不调用向量模型、重排模型或大语言模型。

| 检查项 | 本地模拟结果 | 真实 Dify 仍需验证 |
| --- | --- | --- |
| 原词、同义问法、完整自然语言问题 | 三种请求均能构造并解析预设返回 | 分别记录前三条命中、排序、耗时及漏召回 |
| 追溯 | 3 份样例各回读来源编号、标题、版本、原始 URL、定位、正文哈希 | 实际分段是否带齐六项字段，内容能否逐段对回原文 |
| 撤销 | 注入三次残留命中，引用层全部拦截。三次错版返回也全部拦截 | 删除文档后索引收敛时间及残留命中数 |
| 故障 | 索引失败时清理试验知识库，HTTP 重定向被拒绝 | 本地服务健康状态、数据持久化和失败恢复 |

模拟器固定返回合成样例，不执行分词或语义搜索。**Dify 的实际召回率、同义词能力、延迟和回答质量均未测得。** 在具备环境后，先实测经济索引，再单独评估本地模型，避免把关键词检索结果当成语义检索能力。

## 3　维护成本与采用条件

| 方案 | 维护工作 | 当前决定 |
| --- | --- | --- |
| SQLite | 沿用已有建库、来源校验、版本与发布检查。多跳查询需维护额外 SQL | 保留为默认方案 |
| Neo4j | 需要管理 Java、数据库、凭据、同步、索引、备份与撤销一致性。Cypher 便于表达多种方向的路径 | 当实际问题需要多跳遍历时，用审核后的独立快照扩大评测 |
| Dify | 需要容器、队列、索引、访问控制与检索结果再校验。真实分段和删除行为尚待验证 | 保持隔离，待真实检索、反例、撤销和授权边界全部验证后再决策 |

## 4　复现实验

在仓库根目录使用 PowerShell。普通离线测试只需 Python 3.11 以上，不要求安装 Neo4j 或 Docker。以下命令与本次实验相同，工作目录及输出目录可替换为空的独立目录。

```powershell
$work = 'D:/SITP-phase5/labs'
$out = 'D:/SITP-phase5/deliverables/labs'
New-Item -ItemType Directory -Force $work,$out | Out-Null
$env:TEMP = $work
$env:TMP = $work
$env:PYTHONPATH = "$work/packages"
python -m unittest tests.test_phase5_experiments -v
python -m experiments.phase5.graph_trial --work $work --output $out
python -m experiments.phase5.dify_trial --output $out
```

运行真实 Neo4j 需要 JDK 21、Maven 及隔离目录中的官方驱动。已有 `server-libs` 和 `packages` 时可跳过安装。

```powershell
python -m pip install --target "$work/packages" neo4j==5.28.8 PyYAML==6.0.5
mvn -B -f experiments/phase5/pom.xml "-Dmaven.repo.local=$work/maven-repo" org.apache.maven.plugins:maven-dependency-plugin:3.8.1:copy-dependencies "-DoutputDirectory=$work/server-libs" "-DincludeScope=runtime"
python -m experiments.phase5.graph_trial --work $work --output $out --neo4j
python -m experiments.phase5.graph_demo --output $out
```

Dify 的准备命令只校验公开模板、生成配置，不启动容器。本机的 `official-dify` 已存放所需文件，其他机器可使用上述官方提交的 `docker` 子目录，保留原始 LF 换行。

```powershell
$project = python -m experiments.phase5.compose_lab prepare $work --source "$work/official-dify" --output $out
```

以下为环境允许时的独立联调步骤，本次没有执行。脚本只接受本地 Docker 上下文，检查最终解析的端口与网络后才允许启动。密钥仅在本次进程中生成，项目不可重用。初始化后在本地控制台创建实验专用的知识库 API 密钥，并在交互提示时输入。不要使用生产密钥。若本地网关尚未准备好，等健康检查通过后再联调。

```powershell
python -m experiments.phase5.compose_lab up $project
python -m experiments.phase5.compose_lab check $project
python -m experiments.phase5.dify_trial --live-project $project --output $out
python -m experiments.phase5.compose_lab down $project
```

结果目录中 `graph-comparison.json` 保存两端实测，`graph-browser.json` 保存浏览器核对，`dify-preflight.json` 保存准备状态，`dify-contract.json` 只含模拟记录。真实联调成功后会单独生成 `dify-live.json`。应用代码、正式知识库和用户资料均未接入这些实验。
