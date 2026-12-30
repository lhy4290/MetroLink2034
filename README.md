# MetroLink2034

**捷運蓋好了，城市就真的連通了嗎？**

劉姮妤 Iris Liu · 高雄九區的軌道可達性、接駁選址與政策模擬

[下載作品集 ZIP](https://github.com/lhy4290/MetroLink2034/archive/refs/heads/main.zip) 後解壓縮，開啟 **[app/index.html](app/index.html)**。可離線操作，保留資料夾結構即可查看研究依據。GitHub 的 HTML 檔案頁只展示原始碼。

![MetroLink 2034](docs/portfolio/cover-1440.png)

## Explore the study

Download the ZIP, extract it and open `app/index.html` locally. Choose English in the header. The English translation is a draft. The Chinese version is authoritative.

- [English research brief](reports/P08_research_brief_en.pdf) · [中文技術報告](reports/P08_technical_report.md)
- [研究主張與限制](registry/claims.csv) · [資料字典](docs/DATA_SPEC.md) · [執行紀錄](registry/runs.csv)
- [Desktop](docs/portfolio/after-1440.png) · [Tablet](docs/portfolio/after-768.png) · [Mobile](docs/portfolio/after-390.png)

The scenarios are hypothetical. The estimates describe access to stations, not ridership or official construction schedules. Bus times in Yellow Line east are optimistic and validation trips in Xiaogang–Linyuan are limited. The advantage of P2 depends on Yellow Line east and on reassignment rules. Support for H4 is conditional.

## Scope and reproduction

This snapshot contains the interactive poster, source code, selected reports, model configurations and aggregate evidence. Registry paths and research commit identifiers refer to the original research environment. Raw snapshots, individual zone travel times, local archives and private history are excluded. The full experiments require those inputs. The supplied page already contains validated map classifications.

To rebuild the tables without map inputs, use Python 3.12 and uv from the project root.

```sh
uv sync --frozen
uv run python -m metrolink.app --no-map --out tables-only.html
```

The original analysis and documents used AI coding assistance. The poster was redesigned with Codex. The AI-generated city illustration is conceptual. GIS figures use project data.

## Licence and data sources
No licence has been chosen yet, so no permission to reuse the code or text is given at this point.

- Transport Data eXchange (TDX), Ministry of Transportation and Communications: 交通部運輸資料流通服務平臺
- © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, Open Database License 1.0
- Kaohsiung City Government, Mass Rapid Transit Bureau (高雄市政府捷運工程局) and Urban Development Bureau (都市發展局): planned stations
- Ministry of the Interior (內政部): population by statistical zone, December 2024; zone boundaries
