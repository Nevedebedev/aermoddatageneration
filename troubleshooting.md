# AERMOD Troubleshooting Ledger

Created: 2026-05-31 22:46 CDT

Goal: isolate whether the EDF validation failure is driven by bad inputs, bad geometry, bad meteorology, or AERMOD structural limits. Change one thing per experiment and compare against `baseline_v0`.

## Experiment Matrix

| Experiment | Status | Change | Purpose | Primary outputs |
| --- | --- | --- | --- | --- |
| E0 | [x] Frozen | Current Run 1 point-ready stacks | Baseline point-only | `baseline_v0/outputs/`, `baseline_v0/aermod_run_2021/` |
| E1 | [x] Frozen | Current Run 2 all-sector screening | Baseline all-sector screening | `baseline_v0/outputs/`, `baseline_v0/aermod_run_2021/` |
| E2 | [x] Complete | Run 1 + top-20 per-facility `SRCGROUP`s | Source contribution/apportionment | `outputs/run1_point_srcgroup_*`, `outputs/plots/run1_srcgroups/` |
| E3 | [x] Complete | Run 1 + top-20 facility groups only | Dominant source test | `outputs/run1_top20_isolation_by_sensor_2021.csv` |
| E4 | [ ] Not started | Run 1 + stricter stack QA | Remove bad stack artifacts | TBD |
| E5 | [ ] Blocked | Run 1 + STEERS events | Timing and peak capture | STEERS bulk page/fallback returned 404 |
| E6 | [ ] Not started | Run 1 + KHOU/KGLS ensemble | Met sensitivity | TBD |
| E7 | [ ] Not started | Improved fugitive geometry only | Fugitive contribution | TBD |
| E8 | [ ] Not started | Improved nonpoint/on-road grid | Area-source contribution | TBD |
| E9 | [ ] Not started | All improved sources + best met | Final AERMOD baseline | TBD |
| E10 | [ ] Not started | Scalar/facility correction LOOCV | Inverse correction | TBD |

## Ordered Checklist

1. [x] Freeze current model as baseline v0.
   - Snapshot directory: `baseline_v0/`
   - Locked all-row Run 2 KHOU metric: mean pred 0.104062 ug/m3 vs observed 1.429175 ug/m3, FAC2 0.078097, Pearson r 0.104818.
   - Locked non-calm Run 2 KHOU metric: mean pred 0.113370 ug/m3 vs observed 1.303283 ug/m3, FAC2 0.085082, Pearson r 0.161412, NMB -0.913012.

2. [x] Verify clean point-source-only regulatory baseline exists.
   - Run 1 uses `aermod_run_2021/run1_point_sources_2021.so`.
   - Source map: `aermod_run_2021/run1_point_source_map_2021.csv`.
   - Current point-ready count: 2,742 stack sources.
   - Existing generator enforces latitude/longitude, stack height, diameter, temperature, velocity, annual tons/year, and g/s emission rate; rows with missing or nonpositive stack parameters fail validation before AERMOD input generation.
   - EDF sensor receptor validation already writes hourly POSTFILE output for the 11 coordinate-resolved EDF sensors.

3. [x] Add per-facility `SRCGROUP`s.
   - Active script: `run_run1_srcgroup_diagnostic_2021.py`.
   - Groups: `ALL` plus `FAC001` through `FAC020`, ranked by Run 1 annual benzene tons/year.
   - AERMOD run completed successfully with 0 fatal errors and 21 hourly POSTFILE streams.
   - Outputs:
     - `outputs/run1_top20_benzene_facilities_2021.csv`
     - `outputs/run1_top20_facility_srcgroup_members_2021.csv`
     - `outputs/run1_point_srcgroup_hourly_contrib_2021.csv`
     - `outputs/run1_point_srcgroup_sensor_dominance_2021.csv`
     - `outputs/run1_point_srcgroup_total_metrics_2021.csv`
     - `outputs/plots/run1_srcgroups/`
   - QA: E2 total `ALL` metrics exactly reproduce baseline Run 1 totals, so the grouping run changed attribution only.

4. [ ] Replace county-level area sources.
   - First diagnostic should remove county-level area sources entirely and compare point-only, fugitive-only, point+fugitive, point+county area, and point+all sectors.
   - Replacement geometry priority: facility polygons, census tracts, 1 km grid cells, county polygons only as last resort.
   - On-road should move toward roadway-link or grid allocation.

5. [ ] Fix fugitive source geometry.
   - Add release height, `SYINIT`, `SZINIT`, better facility coordinates, and facility source grouping.
   - Reconsider AREA sources for tank farms, loading racks, wastewater units, and broad fugitive areas.

6. [x] Keep sensor-only diagnostic mode.
   - Current EDF sensor run mode uses 11 EDF receptors and hourly 2021 output.
   - Use the table fields: Run, Sources, Met, Mean pred, Mean obs, FB, FAC2, Pearson r, Spearman, RMSE, NMB.

7. [x] Diagnose by sensor, not only overall.
   - Existing sensor metrics are available in `outputs/aermod_2021_sensor_validation_sensor_metrics.csv`.
   - E2 added dominant top-20 facility group by sensor in `outputs/run1_point_srcgroup_sensor_dominance_2021.csv`.
   - STEERS target queue adds distances from the worst-performing sensors to nearby top-20 facilities in `outputs/steers_collection_targets_2021.csv`.
   - Sensor classes to assign: near-field Ship Channel, transported/background, coastal/sea-breeze-sensitive.

8. [x] Separate magnitude error from timing error.
   - Existing LOOCV result shows scalar correction improves magnitude/FAC2 but leaves Pearson essentially unchanged.
   - Magnitude workflow: emissions/facility/sector scaling and geometry.
   - Timing workflow: meteorology, STEERS episodic emissions, hourly profiles, eventual assimilation/PINN.

9. [ ] Add TCEQ STEERS episodic events.
   - Started collection queue: `outputs/steers_collection_targets_2021.csv`.
   - Start with worst sensors and nearby high-emitting facilities after E2 dominance is available.
   - Convert benzene/VOC event mass to temporary hourly rates and compare peak capture before/after.
   - Current block: the requested TCEQ bulk-data page `https://www.tceq.texas.gov/assets/public/compliance/monops/air/qmbact/qmbact.html` returned HTTP 404, and the requested fallback `https://www.tceq.texas.gov/compliance/monops/air/emission_event_air.html` also returned HTTP 404.
   - The current official searchable Air Emission Event Report Database is reachable at `https://www2.tceq.texas.gov/oce/eer/`, but the bulk quarterly-file URLs were not discoverable from the requested page.
   - RN crosswalk status: `outputs/steers_rn_crosswalk_final.csv` now has selected/confirmed RNs for 12 of the top-20 facilities. Eight facilities remain excluded from EER query because FRS returned no linked TCEQ RN.
   - EER feasibility status: `outputs/eer_2021_event_summary.csv` found 60 events across the selected RNs, including 34,914.28962 lb explicitly reported benzene.

10. [ ] Improve meteorology only after source geometry is cleaner.
    - Preserve KHOU, KGLS, and KHOU/KGLS ensemble comparisons.
    - Defer WRF/MMIF/HRRR work until source geometry and groups are in better shape.

11. [x] Keep background out of validation debugging.
    - Validation stays modeled source contribution vs observed sensor concentration.
    - Background is reserved for final exposure/risk concentration.

12. [x] Use a controlled experiment matrix.
    - Matrix initialized above.
    - Rule: only one modeling change per experiment.

13. [ ] Minimum better-version targets.
    - NMB within +/-30%.
    - FAC2 above 0.3 first, then 0.5 if possible.
    - Pearson r above 0.2 for basic improvement.
    - Spearman above 0.4.
    - Peak capture clearly above baseline.
    - Site-level improvement at the worst sensors.

## Immediate Next 5 Actions

1. [x] Rerun point-source-only with per-facility `SRCGROUP`s.
2. [x] Rank top 20 benzene facilities by annual tons/year.
3. [x] Generate facility contribution outputs at the 11 EDF sensors.
4. [x] Make sensor-by-sensor plots of observed vs total predicted vs top contributing facility.
5. [x] Start STEERS event collection for facilities closest to the worst-performing sensors.

## E2 Results

The grouped Run 1 total concentration reproduces baseline Run 1 exactly:

| Run | Sources | Met | Mean pred | Mean obs | FB | FAC2 | Pearson r | Spearman | RMSE | NMB |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| E2 | Run 1 point-ready stacks with top-20 `SRCGROUP`s | KHOU | 0.049670 | 1.429175 | 1.865652 | 0.023254 | 0.124333 | 0.254220 | 7.189649 | -0.965246 |
| E2 non-calm | Run 1 point-ready stacks with top-20 `SRCGROUP`s | KHOU | 0.054113 | 1.303283 | 1.840540 | 0.025334 | 0.184109 | 0.400479 | 5.553072 | -0.958480 |

Dominant E2 top-20 facility group by sensor, using mean facility contribution:

| Sensor | Dominant group | Facility | Mean facility pred | Mean total Run 1 pred | Share of total |
| --- | --- | --- | ---: | ---: | ---: |
| Channelview | FAC002 | CHANNELVIEW PLANT | 0.024308 | 0.060716 | 0.400 |
| Channelview Drive Water Tower | FAC005 | DEER PARK TERMINAL | 0.017526 | 0.070931 | 0.247 |
| Galena Park | FAC016 | GALENA PARK TERMINAL | 0.067111 | 0.102733 | 0.653 |
| Houston Milby Park | FAC019 | HOUSTON REFINING | 0.005062 | 0.044568 | 0.114 |
| Wallisville Road | FAC006 | BAYTOWN REFINERY | 0.002311 | 0.014902 | 0.155 |
| HRM-3 Haden Road | FAC008 | DEER PARK CHEMICALS | 0.004656 | 0.037699 | 0.123 |
| HRM-7 W Baytown | FAC011 | BAYTOWN OLEFINS PLANT | 0.017031 | 0.061278 | 0.278 |
| Lynchburg Ferry | FAC004 | DEER PARK TERMINAL | 0.016562 | 0.065319 | 0.254 |
| Clinton | FAC016 | GALENA PARK TERMINAL | 0.008915 | 0.044773 | 0.199 |
| Deer Park 2 | FAC008 | DEER PARK CHEMICALS | 0.004365 | 0.023907 | 0.183 |
| Cesar Chavez | FAC019 | HOUSTON REFINING | 0.002416 | 0.020953 | 0.115 |

## E3 Results

E3 was computed directly from E2 `SRCGROUP` output by summing `FAC001` through `FAC020` and dividing by `SRCGROUP ALL`. Because AERMOD concentrations are linear in emissions and the top-20 groups are disjoint, this is equivalent to a top-20-only point-source run for the EDF receptors.

| Sensor | Top-20 fraction of total modeled conc | Dominant facility |
| --- | ---: | --- |
| Wallisville Road | 0.914 | BAYTOWN REFINERY |
| Channelview | 0.913 | CHANNELVIEW PLANT |
| Channelview Drive Water Tower | 0.905 | DEER PARK TERMINAL |
| Lynchburg Ferry | 0.904 | DEER PARK TERMINAL |
| HRM-7 W Baytown | 0.890 | BAYTOWN OLEFINS PLANT |
| Galena Park | 0.844 | GALENA PARK TERMINAL |
| Deer Park 2 | 0.840 | DEER PARK CHEMICALS |
| HRM-3 Haden Road | 0.719 | DEER PARK CHEMICALS |
| Cesar Chavez | 0.583 | HOUSTON REFINING |
| Clinton | 0.515 | GALENA PARK TERMINAL |
| Houston Milby Park | 0.384 | HOUSTON REFINING |

Decision: proceed to STEERS collection for the top-20 facilities before stack QA. The near-field Ship Channel sensors are mostly above 0.75, with HRM-3 still high enough at 0.719 to include. Houston Milby Park, Clinton, and Cesar Chavez look more transported/background or diffuse-source influenced and should not drive the first STEERS pull.

## E5 STEERS Attempt

Initial STEERS bulk-data retrieval stopped before event processing because the requested download pages did not resolve.

| URL | HTTP status | Local capture |
| --- | ---: | --- |
| `https://www.tceq.texas.gov/assets/public/compliance/monops/air/qmbact/qmbact.html` | 404 | `downloads_steers_2021/qmbact.html` |
| `https://www.tceq.texas.gov/compliance/monops/air/emission_event_air.html` | 404 | `downloads_steers_2021/emission_event_air.html` |
| `https://www2.tceq.texas.gov/oce/eer/` | 200 | `downloads_steers_2021/eer_search.html` |

The local `steers_collection_targets_2021.csv` does not contain RN numbers or TCEQ regulated entity IDs. It contains only NEI `facility_id`, `facility_name`, and `srcgroup`. Per the stop condition, do not guess RN numbers. Next viable path is either manual RN lookup in TCEQ Central Registry or scripted use of the live EER/CR Query systems if their form/export endpoints can be verified without guessing.

## E5 RN Crosswalk Resolution

Created and ran `resolve_steers_rn_crosswalk.py`. Outputs:

```text
outputs/frs_rn_coordinate_raw.json
outputs/frs_rn_coordinate_candidates.csv
outputs/steers_rn_crosswalk_final.csv
facility_crosswalk.csv
```

Final selected/confirmed RN targets for EER query:

| Facility | Selected RN | Status |
| --- | --- | --- |
| FAC001 GALVESTON BAY REFINERY | RN102532975 | nearest RN coordinate |
| FAC002 CHANNELVIEW PLANT | RN100633650 | user-confirmed |
| FAC003 DOW TEXAS OPERATIONS FREEPORT | RN104542428 | nearest RN coordinate |
| FAC004 DEER PARK TERMINAL | RN100223007 | nearest RN coordinate |
| FAC005 DEER PARK TERMINAL | RN100210806 | nearest RN coordinate |
| FAC006 BAYTOWN REFINERY | RN105784532 | nearest RN coordinate |
| FAC009 DEER PARK FACILITY | RN100223007 | nearest RN coordinate |
| FAC010 TEXAS CITY CHEMICAL PLANT | RN104579487 | nearest RN coordinate |
| FAC013 CHANNELVIEW COMPLEX | RN100542281 | nearest RN coordinate |
| FAC016 GALENA PARK TERMINAL | RN100237452 | user-confirmed |
| FAC017 PASADENA PLANT | RN100213958 | nearest RN coordinate |
| FAC019 HOUSTON REFINING | RN100218130 | single match |

Excluded for now because no linked TCEQ RN was found through the FRS EIS query: FAC007, FAC008, FAC011, FAC012, FAC014, FAC015, FAC018, and FAC020.

Next step: query the TCEQ Air Emission Event Report database for the 12 selected/confirmed RNs. Do not generate HOUREMIS until 2021 records with confirmed benzene mass are downloaded and parsed.

## E5 EER Feasibility Results

Created and ran:

```text
build_eer_2021_event_summary.py
check_suspicious_eer_candidate_rns_2021.py
```

Outputs:

```text
outputs/eer_2021_event_summary.csv
outputs/eer_2021_events_resolved_rns.csv
outputs/eer_2021_contaminants_resolved_rns.csv
outputs/eer_2021_suspicious_candidate_rn_check.csv
downloads_steers_2021/eer_2021_resolved_rns/
```

The suspicious coordinate-nearest RNs were checked against EER event availability. FAC003 was revised from `RN104542428` to `RN100225945`; FAC006 was revised from `RN105784532` to `RN102579307`.

| RN | Facility | Event count | VOC released lb | Benzene released lb | First event | Last event |
| --- | --- | ---: | ---: | ---: | --- | --- |
| RN102532975 | GALVESTON BAY REFINERY | 0 | 0.0000 | 0.00000 |  |  |
| RN100633650 | CHANNELVIEW PLANT | 2 | 0.0000 | 0.00000 | 03/03/2021 02:32 AM | 03/29/2021 08:00 PM |
| RN100225945 | DOW TEXAS OPERATIONS FREEPORT | 21 | 5488.4200 | 29917.80000 | 01/01/2021 09:00 AM | 12/27/2021 09:00 AM |
| RN100223007 | DEER PARK TERMINAL | 0 | 0.0000 | 0.00000 |  |  |
| RN100210806 | DEER PARK TERMINAL | 3 | 0.0000 | 70.11000 | 10/29/2021 01:40 PM | 12/18/2021 10:38 AM |
| RN102579307 | BAYTOWN REFINERY | 14 | 452.5705 | 1995.22861 | 02/15/2021 02:41 AM | 01/05/2022 10:15 AM |
| RN100223007 | DEER PARK FACILITY | 0 | 0.0000 | 0.00000 |  |  |
| RN104579487 | TEXAS CITY CHEMICAL PLANT | 3 | 0.0000 | 151.47500 | 02/15/2021 11:00 AM | 04/02/2021 12:35 PM |
| RN100542281 | CHANNELVIEW COMPLEX | 10 | 37.5000 | 2411.23501 | 01/12/2021 05:00 AM | 08/27/2021 10:00 PM |
| RN100237452 | GALENA PARK TERMINAL | 1 | 0.0000 | 26.34100 | 02/17/2021 08:30 PM | 02/17/2021 09:00 PM |
| RN100213958 | PASADENA PLANT | 0 | 0.0000 | 0.00000 |  |  |
| RN100218130 | HOUSTON REFINING | 6 | 51.8000 | 342.10000 | 02/15/2021 02:00 AM | 12/03/2021 03:00 PM |

Decision: proceed to event extraction and HOUREMIS generation. EER is not sparse enough to dismiss; explicit benzene event mass is large.

## E5 Pre-HOUREMIS Event Triage

Created and ran:

```text
analyze_dow_freeport_and_eer_inventory_2021.py
```

Outputs:

```text
outputs/dow_freeport_sensor_attribution_2021.csv
outputs/eer_2021_benzene_event_inventory.csv
outputs/eer_2021_benzene_event_mass_ranking.csv
```

Dow Freeport / FAC003 has very large explicit benzene event mass, but it is a weak contributor at the EDF validation sensors:

| Sensor | Dominant facility | Top-20 contribution | Dow Freeport fraction of total point | Dow rank |
| --- | --- | ---: | ---: | ---: |
| Cesar Chavez | HOUSTON REFINING | 0.5828 | 0.0085 | 16 |
| Wallisville Road | BAYTOWN REFINERY | 0.9138 | 0.0066 | 16 |
| Deer Park 2 | DEER PARK CHEMICALS | 0.8404 | 0.0064 | 17 |
| Houston Milby Park | HOUSTON REFINING | 0.3838 | 0.0038 | 16 |
| HRM-3 Haden Road | DEER PARK CHEMICALS | 0.7186 | 0.0037 | 17 |
| Clinton | GALENA PARK TERMINAL | 0.5149 | 0.0037 | 16 |
| Channelview | CHANNELVIEW PLANT | 0.9130 | 0.0019 | 17 |
| Lynchburg Ferry | DEER PARK TERMINAL | 0.9042 | 0.0018 | 17 |
| HRM-7 W Baytown | BAYTOWN OLEFINS PLANT | 0.8904 | 0.0017 | 17 |
| Channelview Drive Water Tower | DEER PARK TERMINAL | 0.9052 | 0.0017 | 17 |
| Galena Park | GALENA PARK TERMINAL | 0.8439 | 0.0015 | 16 |

Event mass concentration:

| Benzene mass class | Event count | Benzene lb |
| --- | ---: | ---: |
| >=100 lb | 12 | 34,450.26862 |
| 10-100 lb | 11 | 450.36100 |
| <10 lb | 37 | 13.66000 |

Top 2 events contain 81.99% of explicit benzene mass; top 10 contain 97.62%.

Decision: first event-augmented AERMOD should not be driven by Dow Freeport alone. Prioritize Ship Channel-relevant event sources such as Baytown Refinery, Channelview Complex, Houston Refining, and local terminal events. Dow Freeport can be included as a sensitivity branch, but baseline source attribution says it is unlikely to explain the worst EDF Ship Channel timing failures.

## E5 Event-Augmented HOUREMIS Validation

Completed:

- [x] Build H1 explicit-benzene HOUREMIS for Ship Channel-relevant facilities: FAC006 Baytown Refinery, FAC013 Channelview Complex, FAC019 Houston Refining, FAC016 Galena Park Terminal.
- [x] Build H2 sensitivity HOUREMIS by adding FAC003 Dow Freeport.
- [x] Ignore VOC-only events; use only explicit benzene mass.
- [x] Convert event mass using `benzene_g = benzene_lb * 453.59237`.
- [x] Use at least 1 hour for event duration when reported event duration is shorter.
- [x] Allocate facility event rate across source IDs by each source's baseline Run 1 `emis_gps` share.
- [x] Write AERMOD 24142-compatible HOUREMIS records with hourly point-source `Q`, `TEMP`, and `VEL`.
- [x] Smoke-test H1 and H2 for 2021-02-15 through 2021-02-21.
- [x] Run full-year H1 and H2 against the 11 EDF sensor receptors.
- [x] Compare H0/H1/H2 by overall, non-calm, calm, and selected sensor metrics.

Files:

```text
build_event_houremis_scenarios_2021.py
validate_event_augmented_aermod_2021.py
aermod_run_2021/houremis/h1_shipchannel_explicit_benzene_2021.hre
aermod_run_2021/houremis/h2_shipchannel_plus_dow_explicit_benzene_2021.hre
aermod_run_2021/aermod_h1_shipchannel_events_edf_sensors_2021.inp
aermod_run_2021/aermod_h2_shipchannel_plus_dow_events_edf_sensors_2021.inp
outputs/event_augmented_houremis_summary_2021.csv
outputs/event_augmented_aermod_overall_metrics_2021.csv
outputs/event_augmented_aermod_sensor_metrics_2021.csv
outputs/event_augmented_aermod_sensor_delta_summary_2021.csv
```

Smoke-test and run checks:

| Scenario | Smoke fatal errors | Full-run fatal errors | Postfile rows |
| --- | ---: | ---: | ---: |
| H1 | 0 | 0 | 96,368 lines |
| H2 | 0 | 0 | 96,368 lines |

Non-calm comparison:

| Scenario | Mean pred ug/m3 | NMB | FAC2 | Pearson r | Spearman rho | Peak capture |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| H0 baseline point | 0.054113 | -0.958480 | 0.025334 | 0.184109 | 0.400479 | 0.208032 |
| H1 Ship Channel events | 0.054651 | -0.958067 | 0.025740 | 0.183175 | 0.400783 | 0.210336 |
| H2 Ship Channel + Dow | 0.054780 | -0.957968 | 0.025782 | 0.183265 | 0.400823 | 0.211982 |

Conclusion: explicit EER benzene events produce only tiny mean concentration increments and do not materially improve temporal validation. This points away from explicit EER benzene events as the main cause of bad hour-to-hour correlation. Next debugging should shift toward meteorology/sub-hourly transport and improved fugitive/nonpoint geometry, while keeping EER HOUREMIS as a completed sensitivity branch.
