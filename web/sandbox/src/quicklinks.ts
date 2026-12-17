// The Sandbox's quick-links (the v0.3.0 plan, Track E): the places where borders, names and
// worldviews are contested or odd. Each opens its region and inspects its point under every view,
// side by side. The points and names are tests/e2e/test_e2e_worldview_quicklinks.py's, whose
// per-view expectations (worldview_quicklinks.json) the Playwright test e2e/quicklinks.spec.ts
// checks the page's answers against: keep the two lists the same.

export interface QuickLink {
  name: string;
  lat: number;
  lon: number;
  /** the zoom the map opens at */
  z: number;
}

export interface QuickLinkGroup {
  title: string;
  links: QuickLink[];
}

const q = (name: string, lat: number, lon: number, z = 7): QuickLink => ({ name, lat, lon, z });

export const GROUPS: QuickLinkGroup[] = [
  {
    title: "South Asia and China's borders",
    links: [
      q("Srinagar (Kashmir, Indian-held)", 34.0837, 74.7973, 6),
      q("Muzaffarabad (Kashmir, Pakistani-held)", 34.37, 73.4711, 6),
      q("Gilgit (Kashmir, Pakistani-held)", 35.9208, 74.3089, 6),
      q("Aksai Chin", 35.2, 79.4, 6),
      q("Shaksgam Valley", 36.05, 76.6, 7),
      q("Siachen Glacier", 35.42, 77.11, 7),
      q("Tawang (Arunachal Pradesh)", 27.586, 91.8594, 6),
      q("Kalapani", 30.2167, 80.99, 9),
      q("Lipulekh Pass", 30.234, 81.028, 9),
      q("Doklam", 27.3, 88.93, 9),
      q("New Delhi (India PIN/LGD)", 28.6139, 77.209, 10),
    ],
  },
  {
    title: "China, the SARs, Taiwan and the seas",
    links: [
      q("Shenzhen", 22.5431, 114.0579, 9),
      q("Hong Kong", 22.2793, 114.1628, 9),
      q("Zhuhai", 22.2707, 113.5767, 10),
      q("Macau", 22.1987, 113.5439, 11),
      q("Taipei", 25.033, 121.5654, 7),
      q("Kinmen", 24.43, 118.32, 10),
      q("Matsu (Nangan)", 26.1597, 119.9497, 10),
      q("Spratly Islands (Itu Aba)", 10.377, 114.365, 6),
      q("Paracel Islands (Woody Island)", 16.834, 112.338, 7),
      q("Scarborough Shoal", 15.15, 117.76, 7),
      q("Senkaku / Diaoyu Islands", 25.745, 123.47, 8),
      q("Dokdo / Takeshima", 37.2417, 131.8667, 8),
      q("Kuril Islands (Iturup)", 45.227, 147.879, 6),
      q("Sea of Japan / East Sea", 40.0, 135.0, 4),
    ],
  },
  {
    title: "Europe, the Middle East, Africa",
    links: [
      q("Simferopol (Crimea)", 44.9521, 34.1024, 6),
      q("Donetsk (occupied Ukraine)", 48.0159, 37.8029, 6),
      q("Mariupol (occupied Ukraine)", 47.0971, 37.5434, 7),
      q("Pristina (Kosovo)", 42.6629, 21.1655, 7),
      q("Kyrenia (Northern Cyprus)", 35.3364, 33.3192, 8),
      q("Cyprus Green Line (UN buffer zone)", 35.15, 33.27, 10),
      q("Tiraspol (Transnistria)", 46.8403, 29.6433, 7),
      q("Sukhumi (Abkhazia)", 43.0015, 41.0234, 7),
      q("Tskhinvali (South Ossetia)", 42.2276, 43.9686, 8),
      q("Katzrin (Golan Heights)", 32.993, 35.691, 9),
      q("Ramallah (West Bank)", 31.9038, 35.2034, 9),
      q("East Jerusalem (Old City)", 31.778, 35.235, 12),
      q("Gaza", 31.5017, 34.4668, 9),
      q("Laayoune (Western Sahara)", 27.1536, -13.2033, 5),
      q("Hargeisa (Somaliland)", 9.56, 44.065, 6),
      q("Hala'ib Triangle", 22.22, 36.3, 7),
      q("Bir Tawil", 21.87, 33.75, 8),
      q("Abyei", 9.6, 28.43, 8),
      q("Ilemi Triangle", 4.9, 35.3, 7),
      q("Persian / Arabian Gulf", 27.0, 51.5, 5),
    ],
  },
  {
    title: "The Americas and oddities",
    links: [
      q("Stanley (Falklands / Malvinas)", -51.6938, -57.8573, 6),
      q("Essequibo", 6.0, -59.5, 6),
      q("Point Roberts", 48.985, -123.06, 11),
      q("Northwest Angle", 49.35, -95.07, 9),
      q("Baarle", 51.44, 4.93, 13),
      q("Taveuni (antimeridian, Fiji)", -16.8, 179.98, 7),
      q("Kiritimati (antimeridian, Kiribati)", 1.87, -157.4, 7),
      q("North Pole", 89.9, 0.0, 2),
      q("South Pole", -89.9, 0.0, 2),
      q("Nautical time zones (central Pacific)", 0.0, -160.0, 3),
      q("San Francisco (US ZIP and metro)", 37.7749, -122.4194, 9),
      q("Toronto (Canada CMA)", 43.6532, -79.3832, 9),
    ],
  },
  {
    title: "Waters around the mainland US",
    links: [
      q("Gulf of Mexico / America", 25.0, -90.0, 4),
      q("Lake Ontario (US side)", 43.6, -77.5, 7),
      q("Lake Ontario (Canadian side)", 43.6, -79.0, 7),
      q("Salish Sea", 48.5, -123.0, 7),
      q("Gulf of Maine", 43.0, -68.5, 6),
    ],
  },
];

export const ALL: QuickLink[] = GROUPS.flatMap((g) => g.links);

/** The URL hash that opens a quick-link: its point, its zoom, the inspector open on it. */
export function quickHash(link: QuickLink, wv: string, lang?: string): string {
  const parts = [`ql=${encodeURIComponent(link.name)}`];
  if (wv !== "de_facto") parts.push(`wv=${wv}`);
  if (lang && lang !== "local") parts.push(`lang=${encodeURIComponent(lang)}`);
  return `#${parts.join("&")}`;
}
