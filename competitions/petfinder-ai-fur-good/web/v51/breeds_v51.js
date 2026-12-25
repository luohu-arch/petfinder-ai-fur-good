// breeds_v51.js — PetFinder.my "AI Fur Good" v5.1 Track D: full 307-breed table (241 dog / 66 cat, verbatim from
// the competition's breed_labels.csv, file order kept) with EN / BM / zh-Hans names for the top-30 Breed1 values
// (14,039 of 14,993 train.csv rows = 93.64%) and a clean fallback: other breeds show the original English name
// (lang="en") inside the v51.breed_other group; id 0 or unknown ids show v51.breed_unknown. Pure ES module.
// BM / zh-Hans names need a native-speaker check before shipping. Academic competition entry, MIT.

export const TRAIN_ROWS = 14993;
export const TYPE = Object.freeze({ DOG: 1, CAT: 2 });
/** [BreedID, Type (1 dog, 2 cat), EN name] x 307. */
const RAW = [
  [1, 1, "Affenpinscher"],
  [2, 1, "Afghan Hound"],
  [3, 1, "Airedale Terrier"],
  [4, 1, "Akbash"],
  [5, 1, "Akita"],
  [6, 1, "Alaskan Malamute"],
  [7, 1, "American Bulldog"],
  [8, 1, "American Eskimo Dog"],
  [9, 1, "American Hairless Terrier"],
  [10, 1, "American Staffordshire Terrier"],
  [11, 1, "American Water Spaniel"],
  [12, 1, "Anatolian Shepherd"],
  [13, 1, "Appenzell Mountain Dog"],
  [14, 1, "Australian Cattle Dog/Blue Heeler"],
  [15, 1, "Australian Kelpie"],
  [16, 1, "Australian Shepherd"],
  [17, 1, "Australian Terrier"],
  [18, 1, "Basenji"],
  [19, 1, "Basset Hound"],
  [20, 1, "Beagle"],
  [21, 1, "Bearded Collie"],
  [22, 1, "Beauceron"],
  [23, 1, "Bedlington Terrier"],
  [24, 1, "Belgian Shepherd Dog Sheepdog"],
  [25, 1, "Belgian Shepherd Laekenois"],
  [26, 1, "Belgian Shepherd Malinois"],
  [27, 1, "Belgian Shepherd Tervuren"],
  [28, 1, "Bernese Mountain Dog"],
  [29, 1, "Bichon Frise"],
  [30, 1, "Black and Tan Coonhound"],
  [31, 1, "Black Labrador Retriever"],
  [32, 1, "Black Mouth Cur"],
  [33, 1, "Black Russian Terrier"],
  [34, 1, "Bloodhound"],
  [35, 1, "Blue Lacy"],
  [36, 1, "Bluetick Coonhound"],
  [37, 1, "Boerboel"],
  [38, 1, "Bolognese"],
  [39, 1, "Border Collie"],
  [40, 1, "Border Terrier"],
  [41, 1, "Borzoi"],
  [42, 1, "Boston Terrier"],
  [43, 1, "Bouvier des Flanders"],
  [44, 1, "Boxer"],
  [45, 1, "Boykin Spaniel"],
  [46, 1, "Briard"],
  [47, 1, "Brittany Spaniel"],
  [48, 1, "Brussels Griffon"],
  [49, 1, "Bull Terrier"],
  [50, 1, "Bullmastiff"],
  [51, 1, "Cairn Terrier"],
  [52, 1, "Canaan Dog"],
  [53, 1, "Cane Corso Mastiff"],
  [54, 1, "Carolina Dog"],
  [55, 1, "Catahoula Leopard Dog"],
  [56, 1, "Cattle Dog"],
  [57, 1, "Caucasian Sheepdog (Caucasian Ovtcharka)"],
  [58, 1, "Cavalier King Charles Spaniel"],
  [59, 1, "Chesapeake Bay Retriever"],
  [60, 1, "Chihuahua"],
  [61, 1, "Chinese Crested Dog"],
  [62, 1, "Chinese Foo Dog"],
  [63, 1, "Chinook"],
  [64, 1, "Chocolate Labrador Retriever"],
  [65, 1, "Chow Chow"],
  [66, 1, "Cirneco dell'Etna"],
  [67, 1, "Clumber Spaniel"],
  [68, 1, "Cockapoo"],
  [69, 1, "Cocker Spaniel"],
  [70, 1, "Collie"],
  [71, 1, "Coonhound"],
  [72, 1, "Corgi"],
  [73, 1, "Coton de Tulear"],
  [74, 1, "Curly-Coated Retriever"],
  [75, 1, "Dachshund"],
  [76, 1, "Dalmatian"],
  [77, 1, "Dandi Dinmont Terrier"],
  [78, 1, "Doberman Pinscher"],
  [79, 1, "Dogo Argentino"],
  [80, 1, "Dogue de Bordeaux"],
  [81, 1, "Dutch Shepherd"],
  [82, 1, "English Bulldog"],
  [83, 1, "English Cocker Spaniel"],
  [84, 1, "English Coonhound"],
  [85, 1, "English Pointer"],
  [86, 1, "English Setter"],
  [87, 1, "English Shepherd"],
  [88, 1, "English Springer Spaniel"],
  [89, 1, "English Toy Spaniel"],
  [90, 1, "Entlebucher"],
  [91, 1, "Eskimo Dog"],
  [92, 1, "Feist"],
  [93, 1, "Field Spaniel"],
  [94, 1, "Fila Brasileiro"],
  [95, 1, "Finnish Lapphund"],
  [96, 1, "Finnish Spitz"],
  [97, 1, "Flat-coated Retriever"],
  [98, 1, "Fox Terrier"],
  [99, 1, "Foxhound"],
  [100, 1, "French Bulldog"],
  [101, 1, "Galgo Spanish Greyhound"],
  [102, 1, "German Pinscher"],
  [103, 1, "German Shepherd Dog"],
  [104, 1, "German Shorthaired Pointer"],
  [105, 1, "German Spitz"],
  [106, 1, "German Wirehaired Pointer"],
  [107, 1, "Giant Schnauzer"],
  [108, 1, "Glen of Imaal Terrier"],
  [109, 1, "Golden Retriever"],
  [110, 1, "Gordon Setter"],
  [111, 1, "Great Dane"],
  [112, 1, "Great Pyrenees"],
  [113, 1, "Greater Swiss Mountain Dog"],
  [114, 1, "Greyhound"],
  [115, 1, "Harrier"],
  [116, 1, "Havanese"],
  [117, 1, "Hound"],
  [118, 1, "Hovawart"],
  [119, 1, "Husky"],
  [120, 1, "Ibizan Hound"],
  [121, 1, "Illyrian Sheepdog"],
  [122, 1, "Irish Setter"],
  [123, 1, "Irish Terrier"],
  [124, 1, "Irish Water Spaniel"],
  [125, 1, "Irish Wolfhound"],
  [126, 1, "Italian Greyhound"],
  [127, 1, "Italian Spinone"],
  [128, 1, "Jack Russell Terrier"],
  [129, 1, "Jack Russell Terrier (Parson Russell Terrier)"],
  [130, 1, "Japanese Chin"],
  [131, 1, "Jindo"],
  [132, 1, "Kai Dog"],
  [133, 1, "Karelian Bear Dog"],
  [134, 1, "Keeshond"],
  [135, 1, "Kerry Blue Terrier"],
  [136, 1, "Kishu"],
  [137, 1, "Klee Kai"],
  [138, 1, "Komondor"],
  [139, 1, "Kuvasz"],
  [140, 1, "Kyi Leo"],
  [141, 1, "Labrador Retriever"],
  [142, 1, "Lakeland Terrier"],
  [143, 1, "Lancashire Heeler"],
  [144, 1, "Leonberger"],
  [145, 1, "Lhasa Apso"],
  [146, 1, "Lowchen"],
  [147, 1, "Maltese"],
  [148, 1, "Manchester Terrier"],
  [149, 1, "Maremma Sheepdog"],
  [150, 1, "Mastiff"],
  [151, 1, "McNab"],
  [152, 1, "Miniature Pinscher"],
  [153, 1, "Mountain Cur"],
  [154, 1, "Mountain Dog"],
  [155, 1, "Munsterlander"],
  [156, 1, "Neapolitan Mastiff"],
  [157, 1, "New Guinea Singing Dog"],
  [158, 1, "Newfoundland Dog"],
  [159, 1, "Norfolk Terrier"],
  [160, 1, "Norwegian Buhund"],
  [161, 1, "Norwegian Elkhound"],
  [162, 1, "Norwegian Lundehund"],
  [163, 1, "Norwich Terrier"],
  [164, 1, "Nova Scotia Duck-Tolling Retriever"],
  [165, 1, "Old English Sheepdog"],
  [166, 1, "Otterhound"],
  [167, 1, "Papillon"],
  [168, 1, "Patterdale Terrier (Fell Terrier)"],
  [169, 1, "Pekingese"],
  [170, 1, "Peruvian Inca Orchid"],
  [171, 1, "Petit Basset Griffon Vendeen"],
  [172, 1, "Pharaoh Hound"],
  [173, 1, "Pit Bull Terrier"],
  [174, 1, "Plott Hound"],
  [175, 1, "Podengo Portugueso"],
  [176, 1, "Pointer"],
  [177, 1, "Polish Lowland Sheepdog"],
  [178, 1, "Pomeranian"],
  [179, 1, "Poodle"],
  [180, 1, "Portuguese Water Dog"],
  [181, 1, "Presa Canario"],
  [182, 1, "Pug"],
  [183, 1, "Puli"],
  [184, 1, "Pumi"],
  [185, 1, "Rat Terrier"],
  [186, 1, "Redbone Coonhound"],
  [187, 1, "Retriever"],
  [188, 1, "Rhodesian Ridgeback"],
  [189, 1, "Rottweiler"],
  [190, 1, "Saint Bernard"],
  [191, 1, "Saluki"],
  [192, 1, "Samoyed"],
  [193, 1, "Sarplaninac"],
  [194, 1, "Schipperke"],
  [195, 1, "Schnauzer"],
  [196, 1, "Scottish Deerhound"],
  [197, 1, "Scottish Terrier Scottie"],
  [198, 1, "Sealyham Terrier"],
  [199, 1, "Setter"],
  [200, 1, "Shar Pei"],
  [201, 1, "Sheep Dog"],
  [202, 1, "Shepherd"],
  [203, 1, "Shetland Sheepdog Sheltie"],
  [204, 1, "Shiba Inu"],
  [205, 1, "Shih Tzu"],
  [206, 1, "Siberian Husky"],
  [207, 1, "Silky Terrier"],
  [208, 1, "Skye Terrier"],
  [209, 1, "Sloughi"],
  [210, 1, "Smooth Fox Terrier"],
  [211, 1, "South Russian Ovtcharka"],
  [212, 1, "Spaniel"],
  [213, 1, "Spitz"],
  [214, 1, "Staffordshire Bull Terrier"],
  [215, 1, "Standard Poodle"],
  [216, 1, "Sussex Spaniel"],
  [217, 1, "Swedish Vallhund"],
  [218, 1, "Terrier"],
  [219, 1, "Thai Ridgeback"],
  [220, 1, "Tibetan Mastiff"],
  [221, 1, "Tibetan Spaniel"],
  [222, 1, "Tibetan Terrier"],
  [223, 1, "Tosa Inu"],
  [224, 1, "Toy Fox Terrier"],
  [225, 1, "Treeing Walker Coonhound"],
  [226, 1, "Vizsla"],
  [227, 1, "Weimaraner"],
  [228, 1, "Welsh Corgi"],
  [229, 1, "Welsh Springer Spaniel"],
  [230, 1, "Welsh Terrier"],
  [231, 1, "West Highland White Terrier Westie"],
  [232, 1, "Wheaten Terrier"],
  [233, 1, "Whippet"],
  [234, 1, "White German Shepherd"],
  [235, 1, "Wire Fox Terrier"],
  [236, 1, "Wire-haired Pointing Griffon"],
  [237, 1, "Wirehaired Terrier"],
  [238, 1, "Xoloitzcuintle/Mexican Hairless"],
  [239, 1, "Yellow Labrador Retriever"],
  [240, 1, "Yorkshire Terrier Yorkie"],
  [307, 1, "Mixed Breed"],
  [241, 2, "Abyssinian"],
  [242, 2, "American Curl"],
  [243, 2, "American Shorthair"],
  [244, 2, "American Wirehair"],
  [245, 2, "Applehead Siamese"],
  [246, 2, "Balinese"],
  [247, 2, "Bengal"],
  [248, 2, "Birman"],
  [249, 2, "Bobtail"],
  [250, 2, "Bombay"],
  [251, 2, "British Shorthair"],
  [252, 2, "Burmese"],
  [253, 2, "Burmilla"],
  [254, 2, "Calico"],
  [255, 2, "Canadian Hairless"],
  [256, 2, "Chartreux"],
  [257, 2, "Chausie"],
  [258, 2, "Chinchilla"],
  [259, 2, "Cornish Rex"],
  [260, 2, "Cymric"],
  [261, 2, "Devon Rex"],
  [262, 2, "Dilute Calico"],
  [263, 2, "Dilute Tortoiseshell"],
  [264, 2, "Domestic Long Hair"],
  [265, 2, "Domestic Medium Hair"],
  [266, 2, "Domestic Short Hair"],
  [267, 2, "Egyptian Mau"],
  [268, 2, "Exotic Shorthair"],
  [269, 2, "Extra-Toes Cat (Hemingway Polydactyl)"],
  [270, 2, "Havana"],
  [271, 2, "Himalayan"],
  [272, 2, "Japanese Bobtail"],
  [273, 2, "Javanese"],
  [274, 2, "Korat"],
  [275, 2, "LaPerm"],
  [276, 2, "Maine Coon"],
  [277, 2, "Manx"],
  [278, 2, "Munchkin"],
  [279, 2, "Nebelung"],
  [280, 2, "Norwegian Forest Cat"],
  [281, 2, "Ocicat"],
  [282, 2, "Oriental Long Hair"],
  [283, 2, "Oriental Short Hair"],
  [284, 2, "Oriental Tabby"],
  [285, 2, "Persian"],
  [286, 2, "Pixie-Bob"],
  [287, 2, "Ragamuffin"],
  [288, 2, "Ragdoll"],
  [289, 2, "Russian Blue"],
  [290, 2, "Scottish Fold"],
  [291, 2, "Selkirk Rex"],
  [292, 2, "Siamese"],
  [293, 2, "Siberian"],
  [294, 2, "Silver"],
  [295, 2, "Singapura"],
  [296, 2, "Snowshoe"],
  [297, 2, "Somali"],
  [298, 2, "Sphynx (hairless cat)"],
  [299, 2, "Tabby"],
  [300, 2, "Tiger"],
  [301, 2, "Tonkinese"],
  [302, 2, "Torbie"],
  [303, 2, "Tortoiseshell"],
  [304, 2, "Turkish Angora"],
  [305, 2, "Turkish Van"],
  [306, 2, "Tuxedo"]
];
export const BREEDS = Object.freeze(Object.fromEntries(RAW.map(([id, type, en]) => [id, Object.freeze([type, en])])));
export const BREED_COUNT = RAW.length;

/** Top-30 Breed1 ids by train.csv frequency (n = row count), with localised names. */
export const TOP30 = Object.freeze([
  Object.freeze({ id: 307, n: 5927, ms: "Baka campuran (anjing)", zh: "混种犬" }),
  Object.freeze({ id: 266, n: 3634, ms: "Kucing domestik bulu pendek", zh: "家猫（短毛）" }),
  Object.freeze({ id: 265, n: 1258, ms: "Kucing domestik bulu sederhana", zh: "家猫（中长毛）" }),
  Object.freeze({ id: 299, n: 342, ms: "Kucing belang", zh: "虎斑猫" }),
  Object.freeze({ id: 264, n: 296, ms: "Kucing domestik bulu panjang", zh: "家猫（长毛）" }),
  Object.freeze({ id: 292, n: 264, ms: "Siam", zh: "暹罗猫" }),
  Object.freeze({ id: 285, n: 221, ms: "Parsi", zh: "波斯猫" }),
  Object.freeze({ id: 141, n: 205, ms: "Labrador Retriever", zh: "拉布拉多寻回犬" }),
  Object.freeze({ id: 205, n: 190, ms: "Shih Tzu", zh: "西施犬" }),
  Object.freeze({ id: 179, n: 167, ms: "Pudel", zh: "贵宾犬" }),
  Object.freeze({ id: 218, n: 162, ms: "Terier", zh: "梗犬" }),
  Object.freeze({ id: 109, n: 151, ms: "Golden Retriever", zh: "金毛寻回犬" }),
  Object.freeze({ id: 254, n: 105, ms: "Kucing tiga warna", zh: "三花猫" }),
  Object.freeze({ id: 103, n: 98, ms: "Gembala Jerman", zh: "德国牧羊犬" }),
  Object.freeze({ id: 243, n: 94, ms: "Bulu Pendek Amerika", zh: "美国短毛猫" }),
  Object.freeze({ id: 20, n: 90, ms: "Beagle", zh: "比格犬" }),
  Object.freeze({ id: 213, n: 89, ms: "Spitz", zh: "狐狸犬" }),
  Object.freeze({ id: 189, n: 88, ms: "Rottweiler", zh: "罗威纳犬" }),
  Object.freeze({ id: 283, n: 73, ms: "Bulu Pendek Oriental", zh: "东方短毛猫" }),
  Object.freeze({ id: 247, n: 71, ms: "Benggala", zh: "孟加拉猫" }),
  Object.freeze({ id: 195, n: 69, ms: "Schnauzer", zh: "雪纳瑞犬" }),
  Object.freeze({ id: 152, n: 67, ms: "Pinscher Mini", zh: "迷你杜宾犬" }),
  Object.freeze({ id: 128, n: 64, ms: "Jack Russell Terier", zh: "杰克罗素梗" }),
  Object.freeze({ id: 78, n: 62, ms: "Doberman", zh: "杜宾犬" }),
  Object.freeze({ id: 306, n: 56, ms: "Kucing tuksedo", zh: "黑白燕尾服猫" }),
  Object.freeze({ id: 303, n: 42, ms: "Kucing tempurung", zh: "玳瑁猫" }),
  Object.freeze({ id: 69, n: 41, ms: "Cocker Spaniel", zh: "可卡犬" }),
  Object.freeze({ id: 76, n: 39, ms: "Dalmatia", zh: "斑点狗" }),
  Object.freeze({ id: 119, n: 37, ms: "Husky", zh: "哈士奇" }),
  Object.freeze({ id: 60, n: 37, ms: "Chihuahua", zh: "吉娃娃" })
]);
export const TOP30_IDS = Object.freeze(TOP30.map((b) => b.id));
/** BM names that are proper-noun loanwords identical to EN (explicit L13 allowlist; zh-Hans has none). */
export const L13_BREED_LOANWORD_ALLOWLIST = Object.freeze({ ms: Object.freeze([141, 205, 109, 20, 213, 189, 195, 69, 119, 60]), "zh-Hans": Object.freeze([]) });
/** Mixed / Domestic group shown first. */
export const FIRST_IDS = Object.freeze([307, 266, 265, 264]);
const TOP = new Map(TOP30.map((b) => [b.id, b]));
const LOCALES = ["en", "ms", "zh-Hans"];

export function top30Coverage() {
  const n = TOP30.reduce((s, b) => s + b.n, 0);
  return { rows: n, of: TRAIN_ROWS, pct: Math.round((n * 10000) / TRAIN_ROWS) / 100 };
}

/** String table for the L13 checker: { en: {"breed.<id>": name}, ms: {...}, "zh-Hans": {...} } over the top-30. */
export function breedsI18nTable() {
  const t = { en: {}, ms: {}, "zh-Hans": {} };
  for (const b of TOP30) {
    t.en["breed." + b.id] = BREEDS[b.id][1];
    t.ms["breed." + b.id] = b.ms;
    t["zh-Hans"]["breed." + b.id] = b.zh;
  }
  return t;
}

/**
 * Run the shipped checkZeroEnglishLeakage over breedsI18nTable() and drop only identical_to_en hits whose id is
 * in L13_BREED_LOANWORD_ALLOWLIST for that locale (no blanket bypass). Returns { ok, checked, raw, hits, allowed }.
 */
export function checkBreedsL13(checkZeroEnglishLeakage) {
  const raw = checkZeroEnglishLeakage(breedsI18nTable());
  const allowed = [];
  const hits = raw.hits.filter((h) => {
    const id = Number(String(h.key).slice(6));
    const ok = h.reason === "identical_to_en" && (L13_BREED_LOANWORD_ALLOWLIST[h.locale] || []).includes(id);
    if (ok) allowed.push(h);
    return !ok;
  });
  return { ok: hits.length === 0, checked: raw.checked, raw: raw.hits.length, hits, allowed: allowed.length };
}

function loc(l) {
  return LOCALES.includes(l) ? l : "en";
}

/**
 * Display label for a breed id. Returns { text, lang, key, group }; key is set (text null) when the caller must
 * localise an i18n key: id 0 / missing / unknown -> v51.breed_unknown.
 */
export function breedLabel(id, locale = "en") {
  const l = loc(locale);
  const n = typeof id === "string" && /^[0-9]{1,3}$/.test(id) ? Number(id) : id;
  if (!Number.isSafeInteger(n) || !Object.prototype.hasOwnProperty.call(BREEDS, n)) return { text: null, lang: null, key: "v51.breed_unknown", group: "unknown" };
  const t = TOP.get(n);
  if (t) return { text: l === "en" ? BREEDS[n][1] : l === "ms" ? t.ms : t.zh, lang: l, key: null, group: "top" };
  return { text: BREEDS[n][1], lang: "en", key: null, group: "other" };
}

function fold(s) {
  return String(s).normalize("NFKC").toLowerCase();
}

/**
 * Options for the Breed1/Breed2 select, filtered by Type (1 dog, 2 cat). Order: Mixed/Domestic first, then the
 * rest of the top-30 by frequency, then A-Z by EN name inside the v51.breed_other group (lang="en").
 * query: plain substring match (no regex) on the display name and the EN name.
 * Returns { groups: [{ key, options: [{ value, text, lang }] }] }.
 */
export function breedOptions(type, locale = "en", { query = "" } = {}) {
  if (type !== 1 && type !== 2) throw new RangeError("type must be 1 (dog) or 2 (cat)");
  const l = loc(locale);
  const q = fold(query).trim();
  const match = (id, text) => q === "" || fold(text).includes(q) || fold(BREEDS[id][1]).includes(q);
  const head = [];
  const ordered = [...FIRST_IDS, ...TOP30_IDS.filter((x) => !FIRST_IDS.includes(x))];
  for (const id of ordered) {
    if (BREEDS[id][0] !== type) continue;
    const lab = breedLabel(id, l);
    if (match(id, lab.text)) head.push({ value: id, text: lab.text, lang: lab.lang });
  }
  const other = RAW.filter(([id, t]) => t === type && !TOP.has(id))
    .map(([id, , en]) => ({ value: id, text: en, lang: "en" }))
    .sort((a, b) => (a.text < b.text ? -1 : a.text > b.text ? 1 : a.value - b.value))
    .filter((o) => match(o.value, o.text));
  return { groups: [{ key: null, options: head }, { key: "v51.breed_other", options: other }] };
}
