# Reference analysis (English vs reference translation)

- Lines: English 615 / reference 615
- Translatable units: English 140 / reference 140 (aligned by position: True)
- Encoding: {'english': 'utf-8', 'reference': 'utf-8', 'english_code_page': 65001, 'reference_code_page': 65001, 'english_crlf_lines': 615, 'reference_crlf_lines': 615}
- Units translated in reference: 132; unchanged: 8
- Header edits (LANGUAGE / AFX_TARG) reproduced automatically: 2

## Unchanged in reference

- `AT_IDD_LAYOUT:AT_IDC_LIST_IMATEMAPPING@L71` "" - tool skips: empty
- `AT_IDD_LAYOUT:AT_IDC_STATIC_PICTURE@L73` "" - tool skips: empty
- `AT_IDD_LAYOUT:AT_IDC_SELECT_BUTTON@L74` "Button1" - tool skips: identifier_like
- `AT_IDD_LAYOUT:AT_IDC_UPDATECTL_CATEGORY@L75` "" - tool skips: empty
- `AT_IDD_PARAMMAPPING:AT_IDC_LIST_PARAMMAPPING@L83` "" - tool skips: empty
- `STR:AT_IDS_LAYOUT@L391` "Layout" - translated by tool; same-as-English tolerated
- `STR:AT_IDS_IMATE@L393` "iMate" - tool skips: only_protected_terms
- `STR:AT_IDS_PARAMETER@L395` "Parameter" - translated by tool; same-as-English tolerated

## Structural differences outside strings that are NOT reproduced (report only)

- line 79: `AT_IDD_PARAMMAPPING DIALOGEX 0, 0, 473, 252` -> `AT_IDD_PARAMMAPPING DIALOGEX 0, 0, 398, 172`
- line 84: `                    "{4EED8BFD-4B7C-49CD-AED5-50CD453E3FD7}",WS_TABSTOP,0,0,473,252` -> `                    "{4EED8BFD-4B7C-49CD-AED5-50CD453E3FD7}",WS_TABSTOP,10,10,378,152`

## Reference quality observations

- Placeholder mismatches between English and reference: 0
- Identical English strings translated inconsistently: 0
