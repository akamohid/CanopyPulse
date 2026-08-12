# Phenology and forecasting methods: reading notes

## Season timing

- Fit a smooth season curve and date the onset with its uncertainty (Gaussian process regression).
- Separate the scene-wide curve from tile-to-tile differences (dynamic factor model).
- Test whether nearby tiles behave alike (Moran's I) and group them into zones (k-means).

## Weather and the camera signal

- Season-long trends say more than single dates; NDVI saturates in dense canopy (Gray et al., 2010).
- Thermal time (degree days above 5 degrees C from 1 January) and chilling days explain much of spring timing (Cannell and Smith, 1983).
- Sky conditions change the light reaching the canopy, so weather should be removed before reading biology.

## Forecasting

- Start with simple baselines: persistence, drift, Holt and ridge regression.
- Deep models such as the LSTM do not always beat linear ones on short series (Zeng et al., 2023).
- Known future weather can be fed to the model as a separate input (Lim et al., 2021).
- Evaluate with a rolling origin and report skill against persistence at 1, 7 and 14 days.
