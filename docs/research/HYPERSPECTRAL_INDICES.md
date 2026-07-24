# Hyperspectral sensing and vegetation indices: reading notes

## Fixed canopy cameras

| Study | Sensor | Record | What we take from it |
|---|---|---|---|
| De Moura et al., 2017 | Tower hyperspectral camera | One dry season | Fixed cameras follow phenology; view and light change the signal |
| Woodgate et al., 2020 (THEMS) | Line scanner, thermal, LiDAR | More than two years | Long runs give large data and need strict frame checks |
| Soudani et al., 2021 | NDVI sensors, RGB, PAR | 13 years, oak forest | Oak benchmark for onset dates |
| Atkins et al., 2020 | PhenoCam, UAV, ground | One spring | Viewpoint shifts dates by days to weeks |

## Index families that fit a 665 to 975 nm camera

- Greenness and structure: NDVI, kNDVI, EVI2, RDVI (Rouse et al., 1974; Camps-Valls et al., 2021).
- Chlorophyll and red edge: CIre, NDRE, MTCI, ND705, VOG1 (Gitelson et al., 2003; Dash and Curran, 2004).
- Leaf water: water band index near 950 to 970 nm (Penuelas et al., 1993).
- Photosynthesis proxy: NIRv (Badgley et al., 2017).

## Limits to keep in mind

- PRI needs 531 nm, which is outside the camera range.
- Indices move with view angle and light (Goerner et al., 2011), so compare within the same scene.
- Without calibration panels the values are relative, so each index needs a reliability flag.
