# 第三方组件与借鉴说明 / Third-Party Notices

本仓库（schvinkk/kk-lingshu）原创部分采用 `LICENSE` 中的《灵素 Lingshu 非商业使用许可 1.0》。

## 运行时依赖（通过 pip 安装，不随仓库再分发）
| 组件 | 用途 | 许可证 |
|---|---|---|
| Python 标准库 | 基础运行时 | PSF License |
| requests | HTTP 访问公开数据库接口 | Apache-2.0 |
| pandas / numpy | 数据处理 | BSD-3-Clause |
| scipy | 统计与最优指派 | BSD-3-Clause |
| networkx | 网络分析 | BSD-3-Clause |
| matplotlib | 图形绘制 | PSF-based (Matplotlib License) |
| python-docx | Word 导出 | MIT |
| openpyxl | Excel 读写 | MIT |

## 第三方数据库（仅通过公开接口访问，不再分发内容）
TCMSP、STRING、KEGG、Open Targets Platform、UniProt、PDB、ChEMBL、PubChem、Enrichr、Reactome、OpenAlex、Europe PMC、Semantic Scholar、SymMap 等，版权与使用条款归各数据库所有者，使用前请遵循各官网条款。

## 借鉴与致敬
本项目管理流程与设计参考了若干开源工具与公开方法学（如 TCMSP、BATMAN-TCM、STRING、cytoHubba、AutoDock Vina、Cytoscape 等公开发表的方法或工具接口），仅通过公开接口或公开方法学引用使用，**未复制其源代码**；其版权归原作者所有，按各自开源许可使用。若发现任何引用不当，请通过 Issues 联系更正。

> 重要：第三方开源项目之所以开放，是为了让研究免费受益。任何人不得将本仓库（含对第三方开源成果的调用能力）用于出售、收费或高价代做；这既违反本仓库许可，也违背开源精神。
