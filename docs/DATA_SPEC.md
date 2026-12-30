# Data Dictionary & Contracts (draft)
每份實際資料另建字典：field, type, unit, null policy, allowed range, original field, derivation, version。以下為最小輸出契約，不宣稱來源端欄位名稱。
| dataset | normalized key/fields | QA |
|---|---|---|
| D001 rail_current | station_id,line_id,physical_station_id,lat,lon,sequence,opening_status,source_id,valid_date | 唯一ID、排序、座標、轉乘及實際營運 |
| D002 bus | route_id,trip_id,direction,stop_id,sequence,lat,lon,service_date,arrival,departure,headway_min,geometry/source | 班表日期、站序、停靠方向、無效班距、服務日 |
| D003 future | station_id,line_id,planned_status,lat,lon,coordinate_method,accuracy_m,opening_plan_year,document_page,source_id,source_version | 所有納入站完整、估計值明確；全部37站只在全市目標 |
| D004 road | node_id,edge_id,u,v,length_m,walk_allowed,bus_allowed,geometry,source_version | CRS、通行性、連通、禁止虛構步橋 |
| D005 population | zone_id,year,age_group,population,source_id | 非負整數、互斥群體、合併人口守恆 |
| D006 boundaries | zone_id,geometry,year,crs,representative_point_method | 對應人口年份、拓樸、未配對數 |
| D007 medical optional | facility_id,type,lat,lon,source,geocode_accuracy | 地址定位、重複、權重限制 |
| Candidate intervention | intervention_id,type,route_id,station_id,stop_ids,headway_min,cycle_min,vehicle_hours,mutual_exclusion_group,scenario_availability,source_ids | 具實際可服務路徑，資源一致，不可用時零效益或已定備援 |
| Travel times | scenario_id,origin_id,group_id,departure_at,model_id,time_min,route_status,rail_station_id | 不可達空時間+UNREACHABLE，截尾另記；不能填0 |
| Results | run_id,scenario_id,metric,group_id,value,unit,denominator,source_artifacts | 不重複人口、正確分母、無虛構數值 |

TDX 候選端點（須按官方API文件實測）：/v2/Bus/Route/City/Kaohsiung、/v2/Bus/StopOfRoute/City/Kaohsiung、/v2/Rail/Metro/StationOfLine/KRTC。其他班表、方向等端點待查。API限額與授權須核查。OSM授權及附加衍生資料限制須確認。
