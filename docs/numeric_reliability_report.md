# Numeric Reliability Report

- Timestamp: 2026-02-04T02:13:49.781374+00:00
- Cases: 24
- Numeric accuracy (before): 33.33%
- Numeric accuracy (after): 95.83%
- Ambiguity rate (after): 20.83%
- False positives without confirmation (after): 0.00%

## Cases improved by the new parser
- duzentos_sessenta: expected=260.0 baseline=60.0 improved=260.0
- mil_duzentos: expected=1200.0 baseline=1000.0 improved=1200.0
- um_mil_duzentos: expected=1200.0 baseline=1000.0 improved=1200.0
- numeric_dot: expected=1200.0 baseline=1.2 improved=1200.0
- numeric_comma: expected=1200.0 baseline=1.2 improved=1200.0
- currency_decimal: expected=1200.5 baseline=50.0 improved=1200.5
- spoken_decimal: expected=2000.5 baseline=2000.0 improved=2000.5
- milhoes: expected=2300000.0 baseline=2000000.0 improved=2300000.0
- cento: expected=100.0 baseline=None improved=100.0
- cento_vinte_cinco: expected=125.0 baseline=25.0 improved=125.0

## Remaining regressions / risky cases
- dois_numeros: expected=200.0 improved=300.0 warnings=['multiple_candidates_close_confidence', 'multiple_numeric_candidates']

## Full case table

| id | expected | baseline | improved | baseline_ok | improved_ok | warnings |
|---|---:|---:|---:|:---:|:---:|---|
| doze_mil | 12000.0 | 12000.0 | 12000.0 | Y | Y |  |
| seis_mil | 6000.0 | 6000.0 | 6000.0 | Y | Y |  |
| dezesseis_mil | 16000.0 | 16000.0 | 16000.0 | Y | Y |  |
| duzentos_sessenta | 260.0 | 60.0 | 260.0 | N | Y |  |
| mil_duzentos | 1200.0 | 1000.0 | 1200.0 | N | Y |  |
| um_mil_duzentos | 1200.0 | 1000.0 | 1200.0 | N | Y |  |
| numeric_dot | 1200.0 | 1.2 | 1200.0 | N | Y | ambiguous_dot_separator, multiple_numeric_candidates |
| numeric_comma | 1200.0 | 1.2 | 1200.0 | N | Y | ambiguous_comma_separator, multiple_numeric_candidates |
| currency_decimal | 1200.5 | 50.0 | 1200.5 | N | Y |  |
| spoken_decimal | 2000.5 | 2000.0 | 2000.5 | N | Y |  |
| milhao | 1000000.0 | 1000000.0 | 1000000.0 | Y | Y |  |
| milhoes | 2300000.0 | 2000000.0 | 2300000.0 | N | Y |  |
| cem | 100.0 | 100.0 | 100.0 | Y | Y |  |
| cento | 100.0 | None | 100.0 | N | Y |  |
| cento_vinte_cinco | 125.0 | 25.0 | 125.0 | N | Y |  |
| giria_contos | 12000.0 | 12.0 | 12000.0 | N | Y | slang_thousand_detected |
| filler_noise | 12000.0 | 12000.0 | 12000.0 | Y | Y |  |
| dois_numeros | 200.0 | 300.0 | 300.0 | N | N | multiple_candidates_close_confidence, multiple_numeric_candidates |
| e_decimal | 34.5 | 84.0 | 34.5 | N | Y | interpreted_connector_as_decimal, multiple_candidates_close_confidence, multiple_numeric_candidates |
| virgula_decimal | 49.9 | 90.0 | 49.9 | N | Y |  |
| negativo | -20.0 | 20.0 | -20.0 | N | Y |  |
| um_e_meio | 1.5 | 1.0 | 1.5 | N | Y | multiple_numeric_candidates |
| dois_mil_vinte_tres | 2023.0 | 2023.0 | 2023.0 | Y | Y |  |
| doze_mil_cinquenta | 12050.0 | 12050.0 | 12050.0 | Y | Y |  |
