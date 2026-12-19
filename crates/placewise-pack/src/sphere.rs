//! Maths on the sphere, the same bits on every platform.
//!
//! Distances, bearings and points along a great circle are `geocoordinates`' (on the IUGG mean
//! sphere; Karney's geodesic on WGS 84), taking any longitude and answering NaN where it refuses;
//! the nearest point of a great-circle arc and the flat-earth approximation are here. Every transcendental is the `libm` crate's, never `f64::sin` and
//! the like, which call the platform's maths library: an answer never depends on the machine.

use core::f64::consts::PI;

use geocoordinates::geodesy::{
    along_track_distance_spherical, cross_track_distance_spherical, destination_spherical, geodesic_distance,
    haversine_distance, initial_bearing_spherical, intermediate_spherical,
};
use geocoordinates::{Coordinate, Crs, Length};

/// The IUGG mean Earth radius, km: the sphere of every spherical measure.
pub const MEAN_RADIUS_KM: f64 = 6371.0088;

/// A point of the unit sphere (x towards 0°N 0°E, z towards the north pole).
pub type Vec3 = [f64; 3];

#[inline]
pub fn dot(u: Vec3, v: Vec3) -> f64 {
    u[0] * v[0] + u[1] * v[1] + u[2] * v[2]
}

#[inline]
pub fn cross(u: Vec3, v: Vec3) -> Vec3 {
    [
        u[1] * v[2] - u[2] * v[1],
        u[2] * v[0] - u[0] * v[2],
        u[0] * v[1] - u[1] * v[0],
    ]
}

#[inline]
pub fn norm(u: Vec3) -> f64 {
    dot(u, u).sqrt()
}

#[inline]
fn scale(u: Vec3, k: f64) -> Vec3 {
    [u[0] * k, u[1] * k, u[2] * k]
}

/// u + k v.
#[inline]
pub fn add_scaled(u: Vec3, v: Vec3, k: f64) -> Vec3 {
    [u[0] + k * v[0], u[1] + k * v[1], u[2] + k * v[2]]
}

/// u scaled to unit length, or None when it is (nearly) zero.
pub fn normalise(u: Vec3) -> Option<Vec3> {
    let n = norm(u);
    (n > 1e-15).then(|| scale(u, 1.0 / n))
}

/// The unit vector of a point given in degrees.
pub fn unit(lat: f64, lon: f64) -> Vec3 {
    let (phi, lam) = (lat.to_radians(), lon.to_radians());
    let (sin_phi, cos_phi) = libm::sincos(phi);
    let (sin_lam, cos_lam) = libm::sincos(lam);
    [cos_phi * cos_lam, cos_phi * sin_lam, sin_phi]
}

/// (lat, lon) in degrees of a unit vector, the longitude in [-180, 180].
pub fn lat_lon(v: Vec3) -> (f64, f64) {
    let lat = libm::asin(v[2].clamp(-1.0, 1.0)).to_degrees();
    (lat, libm::atan2(v[1], v[0]).to_degrees())
}

/// The angle (radians) between unit vectors; atan2 keeps it accurate near 0 and near π.
#[inline]
pub fn angle(u: Vec3, v: Vec3) -> f64 {
    libm::atan2(norm(cross(u, v)), dot(u, v))
}

/// A longitude in [-180, 180).
pub fn wrap_lon(lon: f64) -> f64 {
    (lon + 180.0).rem_euclid(360.0) - 180.0
}

/// The point of the great-circle arc a -> b nearest to p.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct ArcPoint {
    /// the nearest point
    pub at: Vec3,
    /// its angle from p, radians
    pub angle: f64,
    /// how far along the arc it lies, 0 at a to 1 at b
    pub fraction: f64,
}

/// The point of the minor arc a -> b nearest to p (all unit vectors): the foot of the
/// perpendicular when it falls on the arc, else the nearer end (a for a zero-length arc, or
/// when p is a pole of the arc's great circle, every point of which is as near). Undefined for
/// antipodal a and b, which fix no arc.
pub fn nearest_on_arc(p: Vec3, a: Vec3, b: Vec3) -> ArcPoint {
    let normal = cross(a, b);
    let normal_len = norm(normal);
    let degenerate = normal_len < 1e-15;
    let mut on_arc = None;
    if !degenerate {
        let n_hat = scale(normal, 1.0 / normal_len);
        // drop p's component along the great circle's pole and renormalise
        let foot = add_scaled(p, n_hat, -dot(p, n_hat));
        if let Some(foot) = normalise(foot) {
            // on the arc when a -> foot -> b runs the arc's own way
            if dot(cross(a, foot), n_hat) >= 0.0 && dot(cross(foot, b), n_hat) >= 0.0 {
                on_arc = Some(foot);
            }
        }
    }
    let arc = angle(a, b);
    let (at, along) = match on_arc {
        Some(foot) => (foot, angle(a, foot)),
        None if !degenerate && dot(p, b) > dot(p, a) => (b, arc),
        None => (a, 0.0),
    };
    let fraction = if degenerate {
        0.0
    } else {
        (along / arc).clamp(0.0, 1.0)
    };
    ArcPoint {
        at,
        angle: angle(p, at),
        fraction,
    }
}

/// A point in WGS84, its longitude brought into range; None for an impossible one.
pub fn wgs84(lat: f64, lon: f64) -> Option<Coordinate> {
    if !lon.is_finite() {
        return None;
    }
    let lon = if (-180.0..=180.0).contains(&lon) {
        lon
    } else {
        wrap_lon(lon)
    };
    Coordinate::new(lat, lon, Crs::Wgs84).ok()
}

/// Great-circle distance in km on the mean sphere (`geocoordinates`' haversine); NaN for a
/// non-finite point or a latitude beyond ±90. Longitudes beyond ±180 wrap.
pub fn haversine_km(lat1: f64, lon1: f64, lat2: f64, lon2: f64) -> f64 {
    match (wgs84(lat1, lon1), wgs84(lat2, lon2)) {
        (Some(a), Some(b)) => haversine_distance(a, b).map_or(f64::NAN, |d| d.meters() / 1000.0),
        _ => f64::NAN,
    }
}

/// Shortest distance in km on the WGS 84 ellipsoid (`geocoordinates`' Karney geodesic); NaN
/// for a non-finite point or a latitude beyond ±90. Longitudes beyond ±180 wrap.
pub fn geodesic_km(lat1: f64, lon1: f64, lat2: f64, lon2: f64) -> f64 {
    match (wgs84(lat1, lon1), wgs84(lat2, lon2)) {
        (Some(a), Some(b)) => geodesic_distance(a, b).map_or(f64::NAN, |d| d.meters() / 1000.0),
        _ => f64::NAN,
    }
}

/// Heading in degrees [0, 360) at the start of the great circle from point 1 to point 2
/// (`geocoordinates`'): 0 north, 90 east; 0 for coincident points, NaN for an invalid one.
pub fn initial_bearing(lat1: f64, lon1: f64, lat2: f64, lon2: f64) -> f64 {
    match (wgs84(lat1, lon1), wgs84(lat2, lon2)) {
        // two valid points fail only where they are one place, which has no bearing
        (Some(a), Some(b)) => initial_bearing_spherical(a, b).unwrap_or(0.0),
        _ => f64::NAN,
    }
}

/// (lat, lon) reached by travelling `km` from (lat, lon) along the great circle leaving on
/// `bearing` degrees (`geocoordinates`'), on a sphere of `radius_km`; a negative `km` travels
/// the other way. The longitude is in [-180, 180); NaN for invalid input.
pub fn destination(lat: f64, lon: f64, bearing: f64, km: f64, radius_km: f64) -> (f64, f64) {
    let Some(start) = wgs84(lat, lon) else {
        return (f64::NAN, f64::NAN);
    };
    travel(start, bearing, km * (MEAN_RADIUS_KM / radius_km))
}

/// [`destination`] on the mean sphere.
fn travel(start: Coordinate, bearing: f64, km: f64) -> (f64, f64) {
    let bearing = if km < 0.0 { bearing + 180.0 } else { bearing };
    point(destination_spherical(
        start,
        bearing,
        Length::from_meters(km.abs() * 1000.0),
    ))
}

fn point(p: Result<Coordinate, geocoordinates::Error>) -> (f64, f64) {
    p.map_or((f64::NAN, f64::NAN), |p| (p.lat(), wrap_lon(p.lon())))
}

/// (lat, lon) at `fraction` of the way along the great circle from point 1 (0) to point 2 (1)
/// (`geocoordinates`'), or beyond either end; NaN for invalid input.
pub fn along(lat1: f64, lon1: f64, lat2: f64, lon2: f64, fraction: f64) -> (f64, f64) {
    let (Some(a), Some(b)) = (wgs84(lat1, lon1), wgs84(lat2, lon2)) else {
        return (f64::NAN, f64::NAN);
    };
    if (0.0..=1.0).contains(&fraction) {
        return point(intermediate_spherical(a, b, fraction));
    }
    let km = haversine_distance(a, b).map_or(f64::NAN, |d| d.meters() / 1000.0);
    travel(a, initial_bearing_spherical(a, b).unwrap_or(0.0), km * fraction)
}

/// Signed km from point 3 to the great circle through points 1 and 2 (`geocoordinates`', on a
/// sphere of `radius_km`): negative to the left of the direction of travel, positive to the
/// right; NaN where 1 and 2 fix no great circle (coincident or antipodal) or a point is invalid.
pub fn cross_track([lat1, lon1, lat2, lon2, lat3, lon3]: [f64; 6], radius_km: f64) -> f64 {
    on_path([lat1, lon1, lat2, lon2, lat3, lon3], radius_km, |p, a, b| {
        cross_track_distance_spherical(p, a, b)
    })
}

/// Signed km along the great circle through points 1 and 2, from 1 to its closest point to point
/// 3 (`geocoordinates`'): negative behind point 1; NaN as [`cross_track`], and where point 3 is
/// a pole of the circle, every point of which is then as near.
pub fn along_track(points: [f64; 6], radius_km: f64) -> f64 {
    on_path(points, radius_km, |p, a, b| {
        along_track_distance_spherical(p, a, b)
    })
}

fn on_path(
    [lat1, lon1, lat2, lon2, lat3, lon3]: [f64; 6],
    radius_km: f64,
    f: impl Fn(Coordinate, Coordinate, Coordinate) -> Result<Length, geocoordinates::Error>,
) -> f64 {
    match (wgs84(lat1, lon1), wgs84(lat2, lon2), wgs84(lat3, lon3)) {
        (Some(a), Some(b), Some(p)) => {
            f(p, a, b).map_or(f64::NAN, |d| d.meters() / 1000.0 * (radius_km / MEAN_RADIUS_KM))
        }
        _ => f64::NAN,
    }
}

/// Flat-earth approximation of the distance in km, for short hops.
pub fn equirectangular(lat1: f64, lon1: f64, lat2: f64, lon2: f64, radius_km: f64) -> f64 {
    let x = wrap_lon(lon2 - lon1).to_radians() * libm::cos(((lat1 + lat2) / 2.0).to_radians());
    radius_km * libm::hypot(x, (lat2 - lat1).to_radians())
}

/// km to radians on the mean sphere, and back.
#[inline]
pub fn km_to_angle(km: f64) -> f64 {
    km / MEAN_RADIUS_KM
}

#[inline]
pub fn angle_to_km(angle: f64) -> f64 {
    angle * MEAN_RADIUS_KM
}

/// Half a turn: no two points are farther apart.
pub const HALF_TURN: f64 = PI;

#[cfg(test)]
mod tests {
    use super::*;

    fn close(a: f64, b: f64, tol: f64) -> bool {
        (a - b).abs() <= tol
    }

    #[test]
    fn distances() {
        // one degree of a meridian on the mean sphere
        assert!(close(haversine_km(0.0, 0.0, 1.0, 0.0), 111.195_08, 1e-5));
        assert_eq!(haversine_km(10.0, 20.0, 10.0, 20.0), 0.0);
        // longitudes wrap
        assert_eq!(
            haversine_km(10.0, 190.0, 11.0, -170.0),
            haversine_km(10.0, -170.0, 11.0, -170.0)
        );
        assert!(haversine_km(f64::NAN, 0.0, 0.0, 0.0).is_nan());
        assert!(haversine_km(91.0, 0.0, 0.0, 0.0).is_nan());
        // a quarter meridian of WGS 84
        assert!(close(geodesic_km(0.0, 0.0, 90.0, 0.0), 10_001.965_729, 1e-6));
    }

    #[test]
    fn bearings_and_destinations() {
        assert!(close(initial_bearing(0.0, 0.0, 0.0, 10.0), 90.0, 1e-12));
        assert!(close(initial_bearing(0.0, 0.0, 0.0, -10.0), 270.0, 1e-12));
        assert!(close(initial_bearing(0.0, 0.0, 10.0, 0.0), 0.0, 1e-12));
        let (lat, lon) = destination(0.0, 179.9, 90.0, 50.0, MEAN_RADIUS_KM);
        assert!(lat.abs() < 1e-9 && lon < -179.0);
        let (lat, lon) = destination(45.0, 7.0, 30.0, 0.0, MEAN_RADIUS_KM);
        assert!(close(lat, 45.0, 1e-12) && close(lon, 7.0, 1e-12));
        // there and back: the distance travelled
        let (lat, lon) = destination(48.85, 2.35, 123.0, 500.0, MEAN_RADIUS_KM);
        assert!(close(haversine_km(48.85, 2.35, lat, lon), 500.0, 1e-9));
    }

    #[test]
    fn bearings_and_destinations_at_the_edges() {
        assert_eq!(initial_bearing(5.0, 5.0, 5.0, 5.0), 0.0);
        assert!(initial_bearing(91.0, 0.0, 0.0, 0.0).is_nan());
        // backwards is the other way
        let back = destination(10.0, 20.0, 30.0, -100.0, MEAN_RADIUS_KM);
        assert_eq!(back, destination(10.0, 20.0, 210.0, 100.0, MEAN_RADIUS_KM));
        // the same angle on a sphere half the size is half the way
        let half = destination(10.0, 20.0, 30.0, 50.0, MEAN_RADIUS_KM / 2.0);
        assert_eq!(half, destination(10.0, 20.0, 30.0, 100.0, MEAN_RADIUS_KM));
        assert!(destination(10.0, 20.0, f64::NAN, 1.0, MEAN_RADIUS_KM).0.is_nan());
    }

    #[test]
    fn points_along_a_great_circle() {
        let near = |p: (f64, f64), lat, lon| close(p.0, lat, 1e-12) && close(p.1, lon, 1e-12);
        assert!(near(along(0.0, 0.0, 0.0, 10.0, 0.25), 0.0, 2.5));
        assert!(near(along(0.0, 0.0, 0.0, 10.0, 1.5), 0.0, 15.0));
        assert!(near(along(0.0, 0.0, 0.0, 10.0, -0.5), 0.0, -5.0));
        assert!(near(along(3.0, 4.0, 3.0, 4.0, 2.0), 3.0, 4.0));
    }

    #[test]
    fn distances_from_a_path() {
        let east = |lat, lon| [0.0, 0.0, 0.0, 10.0, lat, lon];
        let deg = 111.195_08;
        assert!(close(cross_track(east(1.0, 5.0), MEAN_RADIUS_KM), -deg, 1e-5)); // to its left
        assert!(close(
            along_track(east(1.0, 5.0), MEAN_RADIUS_KM),
            5.0 * deg,
            1e-4
        ));
        assert!(close(
            along_track(east(1.0, -2.0), MEAN_RADIUS_KM),
            -2.0 * deg,
            1e-4
        )); // behind
        assert!(along_track(east(90.0, 0.0), MEAN_RADIUS_KM).is_nan());
        assert!(cross_track([1.0, 1.0, 1.0, 1.0, 5.0, 5.0], MEAN_RADIUS_KM).is_nan());
    }

    #[test]
    fn nearest_points_of_arcs() {
        let (a, b) = (unit(0.0, 0.0), unit(0.0, 10.0));
        // above the middle: the foot of the perpendicular
        let near = nearest_on_arc(unit(1.0, 5.0), a, b);
        assert!(close(angle_to_km(near.angle), 111.195_08, 1e-4));
        assert!(close(near.fraction, 0.5, 1e-12));
        let (lat, lon) = lat_lon(near.at);
        assert!(close(lat, 0.0, 1e-12) && close(lon, 5.0, 1e-12));
        // beyond an end: that end
        let near = nearest_on_arc(unit(0.0, 12.0), a, b);
        assert_eq!((near.at, near.fraction), (b, 1.0));
        let near = nearest_on_arc(unit(1.0, -1.0), a, b);
        assert_eq!((near.at, near.fraction), (a, 0.0));
        // a zero-length arc is its point; a pole of the arc's circle takes the start
        assert_eq!(nearest_on_arc(unit(5.0, 5.0), a, a).at, a);
        let pole = nearest_on_arc(unit(90.0, 0.0), a, b);
        assert!(close(pole.angle, HALF_TURN / 2.0, 1e-12));
    }

    /// The answers to fixed inputs, digested: x86_64 and aarch64 (CI's `bits` job) and every
    /// other platform must give this very digest, bit for bit.
    pub(crate) fn digest() -> String {
        use sha2::{Digest, Sha256};
        let mut seed = 2026u64;
        let mut next = || {
            seed = seed
                .wrapping_mul(6364136223846793005)
                .wrapping_add(1442695040888963407);
            (seed >> 11) as f64 / (1u64 << 53) as f64
        };
        let mut points: Vec<(f64, f64)> = (0..4000)
            .map(|_| {
                (
                    libm::asin(next() * 2.0 - 1.0).to_degrees(),
                    next() * 360.0 - 180.0,
                )
            })
            .collect();
        points.extend_from_slice(&[
            (90.0, 0.0),
            (-90.0, 180.0),
            (0.0, 180.0),
            (0.0, -180.0),
            (1e-9, 1e-9),
        ]);
        let mut h = Sha256::new();
        let mut put = |x: f64| h.update(x.to_bits().to_le_bytes());
        for w in points.windows(3) {
            let [(y1, x1), (y2, x2), (y3, x3)] = [w[0], w[1], w[2]];
            put(haversine_km(y1, x1, y2, x2));
            put(geodesic_km(y1, x1, y2, x2));
            put(initial_bearing(y1, x1, y2, x2));
            let (y, x) = destination(y1, x1, x3, y3.abs() * 100.0, MEAN_RADIUS_KM);
            put(y);
            put(x);
            let (y, x) = along(y1, x1, y2, x2, y3 / 60.0);
            put(y);
            put(x);
            put(cross_track([y1, x1, y2, x2, y3, x3], MEAN_RADIUS_KM));
            put(along_track([y1, x1, y2, x2, y3, x3], MEAN_RADIUS_KM));
            put(equirectangular(y1, x1, y2, x2, MEAN_RADIUS_KM));
            let (a, b, p) = (
                unit(y1, x1),
                unit(y1 + (y2 - y1) * 1e-3, x1 + (x2 - x1) * 1e-3),
                unit(y3, x3),
            );
            let near = nearest_on_arc(p, a, b);
            near.at.iter().copied().for_each(&mut put);
            put(near.angle);
            put(near.fraction);
            let (y, x) = lat_lon(p);
            put(y);
            put(x);
        }
        h.finalize().iter().map(|b| format!("{b:02x}")).collect()
    }

    #[test]
    fn same_bits_on_every_platform() {
        assert_eq!(
            digest(),
            "c3efaaebc7ff7461958cff7e77c27373b9fd8798ee09f1d210015e66c798a089"
        );
    }
}
