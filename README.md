# MetroLink 2034

**Which neighborhoods will still need feeder buses after Kaohsiung expands its metro?**

An independent study by [Iris Liu 劉姮妤](https://lhy4290.github.io/) · Kaohsiung, Taiwan

If every planned extension in the study opens, **175,227 more residents** could reach a metro or light rail station within 15 minutes on a Saturday morning. Yet **591,215 people (64.1%)** would still fall outside that window across the nine districts studied.

MetroLink 2034 maps those gaps and compares ways to spend a limited bus budget. At a budget of 200 vehicle-hours, the best plan for full opening could bring another **123,744 residents** within reach. If a line opens late, the choice of plan depends on whether operators can reassign buses.

[English research brief](reports/P08_research_brief_en.pdf) · [Interactive study (ZIP)](https://github.com/lhy4290/MetroLink2034/archive/refs/heads/main.zip) · [Technical report in Chinese](reports/P08_technical_report.md) · [Personal website](https://lhy4290.github.io/)

![Conceptual illustration of a Kaohsiung neighborhood with a metro station, walking routes and a feeder bus](app/src/city.png)

## Who gains access when rail expands?

The study models access for **921,927 residents in 6,136 statistical zones**. It holds the December 2024 population fixed so that changes in access reflect changes to transport. The 2034 network is a planning scenario. All figures describe modeled access, and none predict passenger numbers or opening dates.

| Saturday morning, walking and scheduled buses | Residents |
|---|---:|
| Within 15 minutes on the existing network | 155,485 |
| Within 15 minutes with all extensions open | 330,712 |
| Outside 15 minutes in all four future rail scenarios | 591,215 |

The model distinguishes persistent gaps from those that appear only when a particular extension opens late. A neighborhood in the first group may need a permanent feeder. A neighborhood in the second may need temporary service until trains start running.

| Corridor | Outside 15 minutes after full build-out | Share of corridor population | Additional residents losing access if the named extension is delayed |
|---|---:|---:|---:|
| Gangshan–Luzhu | 157,443 | 78% | 17,816 (Phase 2B) |
| Yellow Line east | 272,224 | 55% | 128,644 (Yellow Line) |
| Xiaogang–Linyuan | 161,548 | 73% | 20,519 (Xiaogang–Linyuan Line) |

**The largest share and the largest headcount occur in different places.** Gangshan–Luzhu has the highest share outside the time limit. Yellow Line east has the most people outside it, but travel times there were too optimistic in validation. These counts alone cannot establish which line should open first.

## How the study measured a trip

I compared straight-line distance with travel along the street network, then added walking to bus stops, waiting, riding and transferring. For each zone, the model sampled departures every 15 minutes from 7–9 am and 1–3 pm and used the median trip time to an open station in each period.

- **Street layout matters.** Of the residents who appeared to be within walking range by straight-line distance, 26–29% fell outside the limit once the model followed streets.
- **Existing bus coverage is uncertain.** Scheduled buses brought an additional 0.8–2.4% of residents within reach compared with walking alone. For 44,403 residents in 253 zones, the only nearby routes lacked a Saturday timetable. Their actual service remains uncertain.
- **Walking speed changes the equity finding.** In the walking-only comparison with equal speeds, residents aged 65 and over had a 3.8–4.2 percentage point advantage in walking access. At 0.8 m/s for older adults and 1.0 m/s for others, they had a 6.8–9.0 point disadvantage. Local walking-speed observations would help distinguish these cases.

Across both time periods and 11 settings that varied bus travel times or the locations of 37 planned stations, **578,142 to 622,391 residents** remained outside the limit after full build-out. This range describes the scenarios tested.

## What can a fixed feeder budget buy?

I compared 558 service options across 118 routes, including new feeders, extensions and more frequent buses. Each strategy used the same candidate set, population and operating budget. The model recalculated complete trips after selecting each plan.

The table shows **additional residents reaching rail within 15 minutes** compared with the same fully open rail network without new feeders. Figures average the morning and afternoon periods. One vehicle-hour means one bus operating for one hour.

| How services were selected | 80 vehicle-hours | 200 vehicle-hours | 400 vehicle-hours |
|---|---:|---:|---:|
| Prioritize the largest populations | 10,477 | 24,702 | 70,148 |
| Prioritize the largest access gaps | 7,819 | 27,331 | 69,992 |
| Add the highest gain per vehicle-hour at each step | 74,556 | 117,382 | 150,106 |
| Optimize the whole plan for full rail opening | 77,443 | 123,744 | 163,068 |

At the middle budget, optimizing the whole plan brought **123,744 additional residents** within reach. Returns declined from 968 to 619 to 408 people per vehicle-hour as budgets rose.

The two simple rankings used a fixed 10-minute service interval and ignored operating cost. Giving them cost information and matching service intervals narrowed the advantage of benefit-based selection to as little as 1.22 times. The step-by-step and whole-plan methods did not consistently outperform one another across checks.

Giving older residents more weight changed total gains very little. In the slower-walking scenario, the benefit-based plans widened the age gap. **A plan that reaches more people can still leave some groups further behind.**

## What if a line opens late?

One plan maximized access assuming all lines open. A second plan limited the largest shortfall against the best plan for each of four opening schedules. I fixed both plans before testing additional scenarios. In the main comparison, buses assigned to unopened stations stayed idle.

| Rail and bus conditions | Plan for full opening | Plan across schedules |
|---|---:|---:|
| All planned lines open | 123,744 | 112,132 |
| Yellow Line delayed | 84,928 | 122,142 |
| Gangshan–Luzhu phase 2B delayed | 115,720 | 113,880 |
| Xiaogang–Linyuan Line delayed | 115,132 | 112,132 |
| Both Gangshan–Luzhu phases delayed | 102,990 | 97,704 |
| Existing buses run at 25% longer intervals | 128,532 | 114,812 |
| Yellow and Xiaogang–Linyuan lines delayed | 76,318 | 122,142 |
| Only Gangshan–Luzhu phase 2A opens | 68,294 | 123,890 |

Each column shows additional residents reached with **200 vehicle-hours** against the no-intervention baseline for that row. The first four rows informed plan selection. The last four were reserved for testing.

Across budgets and sensitivity checks, the second plan reached **26–95% more people when the Yellow Line was unavailable**, but up to 33% fewer in other cases. It also trailed at every budget when both Gangshan–Luzhu phases were delayed, the only entirely new rail configuration in the test set.

The protection against delay had two important limits.

1. **Location.** Removing Yellow Line east and choosing the services again eliminated a consistent advantage. The evidence for a generally more resilient plan is conditional.
2. **Dispatch flexibility.** When operators could fully reassign buses, the full-opening plan matched or exceeded the alternative in eight of nine comparisons without the Yellow Line. This optimistic test assumes advance knowledge of the delay.

## What planners should verify first

The model used a single Saturday timetable. A comparison with Taiwan’s trip planner found 14 of 16 trips within tolerance in Gangshan–Luzhu, 5 of 12 in Yellow Line east and 5 of 8 in Xiaogang–Linyuan. In Yellow Line east, the model underestimated trip times by **13.6 minutes on average**. The Xiaogang–Linyuan sample covered just four origins. The planner also supplied travel-time inputs, and all reference trips exceeded 15 minutes.

Before committing buses, I would verify missing timetables, time trips near the 15-minute boundary and check which vehicles can be reassigned. About 61–71% of the modeled beneficiaries of the full-opening plan lived within 500 metres of stops on excluded routes. Existing service could therefore reduce the apparent gains. Candidate routes still require site visits and capacity checks.

## About the researcher

I’m [Iris Liu (劉姮妤)](https://lhy4290.github.io/). I study how transport decisions shape access to cities. In this independent project, I combined spatial analysis, multimodal routing and optimization to explore a practical question for Kaohsiung residents. When the nearest station is still too far away, which bus service would make the trip possible?

[Personal website](https://lhy4290.github.io/) · [GitHub](https://github.com/lhy4290)

## Research and data

[Accessibility analysis](reports/P04_gap_analysis.md) · [Feeder allocation](reports/P05_optimization.md) · [Scenario comparisons](reports/P06_robustness.md) · [Evidence for the figures](docs/evidence/P08_number_trace.csv)

Transport data came from Taiwan’s Ministry of Transportation and Communications (TDX, 交通部運輸資料流通服務平臺). Kaohsiung City Government supplied planning documents, and the Ministry of the Interior supplied population and statistical boundaries. Street data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL 1.0.

AI tools assisted with code, documentation and the conceptual city illustration. The analytical maps use study data. The author has not granted a separate reuse licence for the original code or text.
