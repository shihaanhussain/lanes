/* Geographic labels for saved profiles. This directory does not advertise servers.
   ISO 3166-1 alpha-2, grouped by UN M49 geography with TW in Asia and AQ separate.
   https://unstats.un.org/unsd/methodology/m49/ */
(() => {
  "use strict";
  const groups = {
    Africa: "AO BF BI BJ BW CD CF CG CI CM CV DJ DZ EG EH ER ET GA GH GM GN GQ GW IO KE KM LR LS LY MA MG ML MR MU MW MZ NA NE NG RE RW SC SD SH SL SN SO SS ST SZ TD TF TG TN TZ UG YT ZA ZM ZW",
    Americas: "AG AI AR AW BB BL BM BO BQ BR BS BV BZ CA CL CO CR CU CW DM DO EC FK GD GF GL GP GS GT GY HN HT JM KN KY LC MF MQ MS MX NI PA PE PM PR PY SR SV SX TC TT US UY VC VE VG VI",
    Antarctica: "AQ",
    Asia: "AE AF AM AZ BD BH BN BT CN CY GE HK ID IL IN IQ IR JO JP KG KH KP KR KW KZ LA LB LK MM MN MO MV MY NP OM PH PK PS QA SA SG SY TH TJ TL TM TR TW UZ VN YE",
    Europe: "AD AL AT AX BA BE BG BY CH CZ DE DK EE ES FI FO FR GB GG GI GR HR HU IE IM IS IT JE LI LT LU LV MC MD ME MK MT NL NO PL PT RO RS RU SE SI SJ SK SM UA VA",
    Oceania: "AS AU CC CK CX FJ FM GU HM KI MH MP NC NF NR NU NZ PF PG PN PW SB TK TO TV UM VU WF WS"
  };

  const english = new Intl.DisplayNames("en", { type: "region" });
  const local = new Intl.DisplayNames(undefined, { type: "region" });
  const aliases = {
    AE: "UAE|Emirates", BR: "Brasil",
    CD: "Democratic Republic of the Congo|DR Congo|DRC|Congo Kinshasa",
    CG: "Republic of the Congo|Congo Brazzaville", CH: "Schweiz|Suisse|Svizzera",
    CI: "Ivory Coast", CN: "China|中国", CV: "Cabo Verde", CZ: "Czech Republic",
    DE: "Deutschland", EG: "مصر", ES: "España", GB: "UK|U.K.|Great Britain|Britain|England|Scotland|Wales|Northern Ireland",
    GR: "Ελλάδα", HK: "Hong Kong|香港", IN: "भारत", IR: "Iran", IT: "Italia", JP: "日本|Nippon",
    KR: "Republic of Korea|대한민국|한국", LA: "Laos", MM: "Burma|Myanmar", MO: "Macau|Macao",
    NL: "Holland|Nederland", NZ: "Aotearoa", PH: "Pilipinas", PL: "Polska", PS: "Palestine",
    RU: "Russian Federation|Россия", SA: "KSA|السعودية", SE: "Sverige", SZ: "Swaziland",
    TL: "East Timor", TR: "Türkiye|Turkey", TW: "台灣|台湾", UA: "Україна",
    US: "USA|U.S.A.|U.S.|United States of America|America", VA: "Vatican|Holy See", VN: "Viet Nam"
  };

  const normalize = value => String(value ?? "").toLowerCase().normalize("NFKD")
    .replace(/\p{M}/gu, "").replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  const list = Object.freeze(Object.entries(groups).flatMap(([region, codes]) =>
    codes.split(" ").map(code => Object.freeze({ code, name: english.of(code), region }))
  ).sort((a, b) => a.name.localeCompare(b.name, "en")));
  const index = list.map(place => ({
    place,
    labels: [place.name, local.of(place.code), place.region, ...(aliases[place.code] || "").split("|")].map(normalize)
  }));

  function search(query) {
    const q = normalize(query);
    if (!q) return list.slice();
    const exact = [], partial = [];
    for (const { place, labels } of index) {
      if (place.code.toLowerCase() === q || labels.includes(q)) exact.push(place);
      else if (labels.some(name => name.includes(q))) partial.push(place);
    }
    return exact.concat(partial);
  }

  // A location hint only. Never use an abbreviation, server address or ambiguous
  // substring to choose a connection. Prefer the longest overlapping name.
  const names = list.map(p => [p.code, normalize(p.name)]).concat([
    ["TR", "turkey"], ["TR", "turkiye"], ["CZ", "czech republic"],
    ["GB", "great britain"], ["CI", "ivory coast"], ["US", "united states of america"],
    ["CD", "democratic republic of the congo"], ["CG", "republic of the congo"],
    ["HK", "hong kong"], ["MO", "macau"], ["MO", "macao"], ["MM", "myanmar"]
  ]).sort((a, b) => b[1].length - a[1].length);
  function guess(profileName) {
    if (typeof profileName !== "string" || /[\/@]|[\p{L}\p{N}]\.[\p{L}\p{N}]{2}/u.test(profileName)) return "";
    let remaining = " " + normalize(profileName) + " ";
    let found = "";
    for (const [code, name] of names) {
      const label = " " + name + " ";
      if (!remaining.includes(label)) continue;
      if (found && found !== code) return "";
      found = code;
      remaining = remaining.replaceAll(label, " ");
    }
    return found;
  }
  window.VpnPlaces = Object.freeze({ list, search, guess });
})();
