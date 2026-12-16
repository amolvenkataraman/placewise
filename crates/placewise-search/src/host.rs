//! What search asks of the application around it: the reference tables that say what a text
//! names (countries, regions, city aliases, coordinates), where points are (reverse lookup's
//! country and admin1), and the application's override rules.
//!
//! What a text names is answered by default from the reference tables
//! (`placewise_engine::reference`, through [`crate::reading`] and [`crate::coords`]), the same for
//! every client; an application may still answer differently by overriding those methods. Where
//! points are and the override rules are the application's: [`TablesHost`] knows neither.

use crate::Error;

/// A city's other name: (the city's name, its country alpha-2, its admin1 code or None).
pub type CityAlias = (String, String, Option<String>);

/// Where a point is: (country alpha-2, admin1 code), each None when unknown.
pub type Where = (Option<String>, Option<String>);

pub trait Host {
    /// The (country alpha-2, admin1 code or None) readings of a text naming a country or region
    /// ("IL", "Ontario", "CA": California, then Canada), likeliest first; none for other text.
    fn readings(&self, text: &str) -> Result<Vec<(String, Option<String>)>, Error> {
        Ok(crate::reading::reading_pairs(text))
    }

    /// The city a name is another name of (Bombay: Mumbai, IN, MH), if any.
    fn city_alias(&self, name: &str) -> Result<Option<CityAlias>, Error> {
        Ok(crate::reading::city_alias(name).map(|a| (a.city.clone(), a.country.clone(), a.admin1.clone())))
    }

    /// The id of the curated region a name means (GTA: region:gta), if any.
    fn region_id(&self, name: &str) -> Result<Option<String>, Error> {
        Ok(crate::reading::region_id(name).map(str::to_string))
    }

    /// The point a text written as coordinates (or a map URL) means, if it is one.
    fn coordinates(&self, text: &str) -> Result<Option<(f64, f64)>, Error> {
        Ok(crate::coords::parse(text).ok())
    }

    /// Where each point is, as reverse lookup has it on the de facto view.
    fn locate(&self, lat: &[f64], lon: &[f64]) -> Result<Vec<Where>, Error>;

    /// Ids the application's override rules give a name, highest precedence first.
    fn override_ids(
        &self,
        raw: &str,
        country: Option<&str>,
        near: Option<(f64, f64)>,
    ) -> Result<Vec<String>, Error>;

    /// Whether a park's name only says what kind of land it is ("Open Space").
    fn generic_park(&self, name: &str) -> Result<bool, Error> {
        Ok(placewise_engine::reference::Reference::get().generic_park(name))
    }
}

/// A host of the reference tables alone: what a text names, as every client reads it, but no
/// point located and no override rules.
#[derive(Debug, Default, Clone, Copy)]
pub struct TablesHost;

impl Host for TablesHost {
    fn locate(&self, lat: &[f64], _: &[f64]) -> Result<Vec<Where>, Error> {
        Ok(vec![(None, None); lat.len()])
    }

    fn override_ids(&self, _: &str, _: Option<&str>, _: Option<(f64, f64)>) -> Result<Vec<String>, Error> {
        Ok(Vec::new())
    }
}

/// A host that knows nothing: no readings, aliases, regions or overrides, and nowhere located.
#[derive(Debug, Default, Clone, Copy)]
pub struct NoHost;

impl Host for NoHost {
    fn readings(&self, _: &str) -> Result<Vec<(String, Option<String>)>, Error> {
        Ok(Vec::new())
    }

    fn city_alias(&self, _: &str) -> Result<Option<CityAlias>, Error> {
        Ok(None)
    }

    fn region_id(&self, _: &str) -> Result<Option<String>, Error> {
        Ok(None)
    }

    fn coordinates(&self, _: &str) -> Result<Option<(f64, f64)>, Error> {
        Ok(None)
    }

    fn locate(&self, lat: &[f64], _: &[f64]) -> Result<Vec<Where>, Error> {
        Ok(vec![(None, None); lat.len()])
    }

    fn override_ids(&self, _: &str, _: Option<&str>, _: Option<(f64, f64)>) -> Result<Vec<String>, Error> {
        Ok(Vec::new())
    }

    fn generic_park(&self, _: &str) -> Result<bool, Error> {
        Ok(false)
    }
}
