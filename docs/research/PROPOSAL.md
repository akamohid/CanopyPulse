# Project proposal: CanopyPulse

**Title:** Multimodal Deep Learning for Hyperspectral Canopy Stress Monitoring at BIFoR FACE

**Team:** Mohid Arshad (455977), Mohammad Hasnain (462247), Tahir Mehmood (458593)

**Supervisor:** Dr. Zuhair Zafar. **Co-supervisor:** Dr. Muhammad Moazam Fraz. BS Data Science, SEECS, NUST.

## Problem

Two hyperspectral cameras at BIFoR FACE record the oak canopy every 10 to 12 minutes. The archive is large, unlabelled and uncalibrated, and there is no tool to clean it, turn it into daily canopy signals, test which models predict them, and share the results clearly.

## Objectives

1. Check and organise every image in the 2026 archive.
2. Extract canopy tile spectra and compute vegetation indices.
3. Date the start of the season with uncertainty and map its spatial structure.
4. Compare simple forecasting baselines with deep learning.
5. Join the camera record with BIFoR weather, soil and leaf data.
6. Publish everything on an open dashboard with the source of every number.

## Plan

| Phase | Work |
|---|---|
| Research | BIFoR FACE, elevated CO2, hyperspectral sensing |
| Literature review | Indices, phenology, forecasting |
| Build | Pipeline modules M1 to M8 |
| Site data | Modules M9 to M12 |
| Product | Backend, analytics dashboard, deployment (M13 to M15) |
