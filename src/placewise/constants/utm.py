"""UTM and UPS on WGS84: the grids' parameters (geocoordinates computes with its own)."""

# --- UTM ---
UTM_K0 = 0.9996  # central-meridian scale factor
UTM_FALSE_EASTING_M = 500_000.0
UTM_FALSE_NORTHING_SOUTH_M = 10_000_000.0  # southern hemisphere only, so northings stay positive
UTM_ZONE_WIDTH_DEG = 6.0
# UTM is defined on [-80, 84); beyond that UPS takes over
UTM_MIN_LAT = -80.0
UTM_MAX_LAT = 84.0

# --- UPS ---
UPS_K0 = 0.994  # scale at the pole
UPS_FALSE_EASTING_M = 2_000_000.0
UPS_FALSE_NORTHING_M = 2_000_000.0
