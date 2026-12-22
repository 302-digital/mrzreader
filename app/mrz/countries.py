"""English names for the three-letter codes used in an MRZ.

ISO 3166-1 alpha-3 plus the codes ICAO 9303 part 3 adds: Germany's one-letter "D",
British nationality classes, organizations and stateless/refugee documents.
"""

from __future__ import annotations

_ISO = """
AFG Afghanistan|ALA Aland Islands|ALB Albania|DZA Algeria|ASM American Samoa|AND Andorra|AGO Angola
AIA Anguilla|ATA Antarctica|ATG Antigua and Barbuda|ARG Argentina|ARM Armenia|ABW Aruba|AUS Australia
AUT Austria|AZE Azerbaijan|BHS Bahamas|BHR Bahrain|BGD Bangladesh|BRB Barbados|BLR Belarus|BEL Belgium
BLZ Belize|BEN Benin|BMU Bermuda|BTN Bhutan|BOL Bolivia|BES Bonaire, Sint Eustatius and Saba
BIH Bosnia and Herzegovina|BWA Botswana|BVT Bouvet Island|BRA Brazil|IOT British Indian Ocean Territory
BRN Brunei Darussalam|BGR Bulgaria|BFA Burkina Faso|BDI Burundi|CPV Cabo Verde|KHM Cambodia|CMR Cameroon
CAN Canada|CYM Cayman Islands|CAF Central African Republic|TCD Chad|CHL Chile|CHN China
CXR Christmas Island|CCK Cocos (Keeling) Islands|COL Colombia|COM Comoros|COG Congo
COD Democratic Republic of the Congo|COK Cook Islands|CRI Costa Rica|CIV Cote d'Ivoire|HRV Croatia
CUB Cuba|CUW Curacao|CYP Cyprus|CZE Czechia|DNK Denmark|DJI Djibouti|DMA Dominica|DOM Dominican Republic
ECU Ecuador|EGY Egypt|SLV El Salvador|GNQ Equatorial Guinea|ERI Eritrea|EST Estonia|SWZ Eswatini
ETH Ethiopia|FLK Falkland Islands|FRO Faroe Islands|FJI Fiji|FIN Finland|FRA France|GUF French Guiana
PYF French Polynesia|ATF French Southern Territories|GAB Gabon|GMB Gambia|GEO Georgia|DEU Germany
GHA Ghana|GIB Gibraltar|GRC Greece|GRL Greenland|GRD Grenada|GLP Guadeloupe|GUM Guam|GTM Guatemala
GGY Guernsey|GIN Guinea|GNB Guinea-Bissau|GUY Guyana|HTI Haiti|HMD Heard Island and McDonald Islands
VAT Holy See|HND Honduras|HKG Hong Kong|HUN Hungary|ISL Iceland|IND India|IDN Indonesia|IRN Iran
IRQ Iraq|IRL Ireland|IMN Isle of Man|ISR Israel|ITA Italy|JAM Jamaica|JPN Japan|JEY Jersey|JOR Jordan
KAZ Kazakhstan|KEN Kenya|KIR Kiribati|PRK North Korea|KOR South Korea|KWT Kuwait|KGZ Kyrgyzstan
LAO Laos|LVA Latvia|LBN Lebanon|LSO Lesotho|LBR Liberia|LBY Libya|LIE Liechtenstein|LTU Lithuania
LUX Luxembourg|MAC Macao|MDG Madagascar|MWI Malawi|MYS Malaysia|MDV Maldives|MLI Mali|MLT Malta
MHL Marshall Islands|MTQ Martinique|MRT Mauritania|MUS Mauritius|MYT Mayotte|MEX Mexico|FSM Micronesia
MDA Moldova|MCO Monaco|MNG Mongolia|MNE Montenegro|MSR Montserrat|MAR Morocco|MOZ Mozambique
MMR Myanmar|NAM Namibia|NRU Nauru|NPL Nepal|NLD Netherlands|NCL New Caledonia|NZL New Zealand
NIC Nicaragua|NER Niger|NGA Nigeria|NIU Niue|NFK Norfolk Island|MKD North Macedonia
MNP Northern Mariana Islands|NOR Norway|OMN Oman|PAK Pakistan|PLW Palau|PSE Palestine|PAN Panama
PNG Papua New Guinea|PRY Paraguay|PER Peru|PHL Philippines|PCN Pitcairn|POL Poland|PRT Portugal
PRI Puerto Rico|QAT Qatar|REU Reunion|ROU Romania|RUS Russian Federation|RWA Rwanda
BLM Saint Barthelemy|SHN Saint Helena, Ascension and Tristan da Cunha|KNA Saint Kitts and Nevis
LCA Saint Lucia|MAF Saint Martin|SPM Saint Pierre and Miquelon|VCT Saint Vincent and the Grenadines
WSM Samoa|SMR San Marino|STP Sao Tome and Principe|SAU Saudi Arabia|SEN Senegal|SRB Serbia
SYC Seychelles|SLE Sierra Leone|SGP Singapore|SXM Sint Maarten|SVK Slovakia|SVN Slovenia
SLB Solomon Islands|SOM Somalia|ZAF South Africa|SGS South Georgia and the South Sandwich Islands
SSD South Sudan|ESP Spain|LKA Sri Lanka|SDN Sudan|SUR Suriname|SJM Svalbard and Jan Mayen|SWE Sweden
CHE Switzerland|SYR Syria|TWN Taiwan|TJK Tajikistan|TZA Tanzania|THA Thailand|TLS Timor-Leste|TGO Togo
TKL Tokelau|TON Tonga|TTO Trinidad and Tobago|TUN Tunisia|TUR Turkiye|TKM Turkmenistan
TCA Turks and Caicos Islands|TUV Tuvalu|UGA Uganda|UKR Ukraine|ARE United Arab Emirates
GBR United Kingdom|USA United States|UMI United States Minor Outlying Islands|URY Uruguay
UZB Uzbekistan|VUT Vanuatu|VEN Venezuela|VNM Viet Nam|VGB British Virgin Islands
VIR United States Virgin Islands|WLF Wallis and Futuna|ESH Western Sahara|YEM Yemen|ZMB Zambia
ZWE Zimbabwe
"""

_ICAO = {
    "D": "Germany",
    "GBD": "British Overseas Territories Citizen",
    "GBN": "British National (Overseas)",
    "GBO": "British Overseas Citizen",
    "GBP": "British Protected Person",
    "GBS": "British Subject",
    "RKS": "Kosovo",
    "EUE": "European Union",
    "UNO": "United Nations",
    "UNA": "United Nations specialized agency",
    "UNK": "United Nations Interim Administration Mission in Kosovo",
    "XXA": "Stateless person",
    "XXB": "Refugee (1951 Convention)",
    "XXC": "Refugee (other)",
    "XXX": "Unspecified nationality",
    "XOM": "Sovereign Military Order of Malta",
    "XCC": "Caribbean Community",
    "XPO": "Interpol",
    "UTO": "Utopia",   # the specimen state of ICAO 9303
}

NAMES: dict[str, str] = {
    code: name
    for entry in _ISO.replace("\n", "|").split("|") if entry.strip()
    for code, name in [entry.strip().split(" ", 1)]
} | _ICAO


def country_name(code: str | None) -> str | None:
    """English name for an MRZ state or nationality code; None if the code is unknown."""
    return NAMES.get((code or "").replace("<", "").strip().upper())
