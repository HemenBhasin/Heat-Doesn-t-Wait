"""Turns one ward's pulled data (AQI, temperature, population) into a short
plain-language summary and a list of actions.

All thresholds are at the top of the file so they are easy to change.
"""

# AQI categories (CPCB scale). Each entry is (highest AQI in the band, name).
AQI_BANDS = [
    (50, "Good"),
    (100, "Satisfactory"),
    (200, "Moderate"),
    (300, "Poor"),
    (400, "Very Poor"),
    (float("inf"), "Severe"),
]

# Temperature bands in °C. Each entry is (lowest temperature in the band, name).
HEAT_BANDS = [
    (45, "Extreme heat"),
    (40, "Heat wave level"),
    (37, "Very hot"),
    (30, "Warm"),
    (float("-inf"), "No heat stress"),
]

AQI_ACTIONS = {
    "Severe": [
        "Issue a health alert: everyone should limit time outdoors, and children, older people and people with heart or lung conditions should stay indoors.",
        "Pause dust-producing work such as construction and demolition, and enforce the ban on burning waste.",
        "Increase road sweeping and water sprinkling, and restrict heavy diesel vehicles on the main roads.",
        "Move school and sports activities indoors, and advise people to wear N95 masks outside.",
    ],
    "Very Poor": [
        "Issue a health advisory for children, older people and people with heart or lung conditions.",
        "Enforce dust control at construction sites and stop open burning of waste.",
        "Increase road sweeping and water sprinkling on dusty roads.",
    ],
    "Poor": [
        "Advise sensitive groups to avoid long or heavy outdoor activity.",
        "Check dust control at construction sites and watch for open burning.",
    ],
    "Moderate": [
        "People with asthma or heart conditions should limit long outdoor exercise.",
    ],
}

HEAT_ACTIONS = {
    "Extreme heat": [
        "Activate the heat action plan for this ward and issue a red alert.",
        "Open cooling centres and shaded rest points, and keep drinking-water points working.",
        "Stop outdoor work between 12 pm and 4 pm, and check on older people and people living alone.",
    ],
    "Heat wave level": [
        "Issue a heat wave alert and open cooling centres or shaded rest points.",
        "Keep drinking-water points working, and avoid outdoor work in the afternoon.",
    ],
    "Very hot": [
        "Issue a heat advisory: drink water often and avoid long periods in the afternoon sun.",
        "Make sure drinking-water points are working.",
    ],
}

# Categories that count as a real problem
AQI_PROBLEM = {"Poor", "Very Poor", "Severe"}
HEAT_PROBLEM = {"Very hot", "Heat wave level", "Extreme heat"}


def aqi_category(aqi):
    if aqi is None:
        return None
    for upper, name in AQI_BANDS:
        if aqi <= upper:
            return name


def heat_level(temp_c):
    if temp_c is None:
        return None
    for lowest, name in HEAT_BANDS:
        if temp_c >= lowest:
            return name


def build_summary(ward, large_population_cutoff):
    """ward: dict with ward_id, ward_name, zone, population, aqi, temperature_c."""
    aqi = ward["aqi"]
    temp = ward["temperature_c"]
    category = aqi_category(aqi)
    heat = heat_level(temp)
    large_population = (
        ward["population"] is not None
        and large_population_cutoff is not None
        and ward["population"] >= large_population_cutoff
    )

    # --- What we know about the ward ---
    who = f"{ward['ward_name'].title()} (ward {ward['ward_id']}"
    if ward.get("zone"):
        zone = ward["zone"]
        who += f", {zone}" if "zone" in zone.lower() else f", {zone} zone"
    if ward["population"]:
        who += f", about {ward['population']:,} residents"
    who += ")"

    readings = []
    if aqi is not None:
        readings.append(f"an air quality reading of {aqi:.0f} ({category})")
    if temp is not None:
        readings.append(f"a temperature of {temp:.1f}°C ({heat.lower()})")
    if readings:
        sentence1 = f"{who} currently has {' and '.join(readings)}."
    else:
        sentence1 = f"{who} has no AQI or temperature reading right now."

    # --- What the problem is ---
    air_problem = category in AQI_PROBLEM
    heat_problem = heat in HEAT_PROBLEM
    if air_problem and heat_problem:
        sentence2 = "Both air pollution and heat need action."
    elif air_problem:
        sentence2 = "Air pollution is the main problem. Heat is not a concern at this temperature."
        if heat is None:
            sentence2 = "Air pollution is the main problem."
    elif heat_problem:
        sentence2 = "Heat is the main problem. Air quality is not a serious concern."
    elif category == "Moderate":
        sentence2 = "There is no serious problem, but air quality needs watching."
    elif aqi is None and temp is None:
        sentence2 = "There is not enough data to say what needs to be done."
    else:
        sentence2 = "There is no urgent problem right now."

    # --- What to do ---
    actions = []
    actions += AQI_ACTIONS.get(category, [])
    actions += HEAT_ACTIONS.get(heat, [])
    if actions and large_population:
        actions.insert(
            0,
            f"Treat this ward as a priority: it has a large population "
            f"({ward['population']:,} residents), so more people are exposed.",
        )
    if not actions:
        if aqi is None and temp is None:
            actions = ["Wait for the next data update. There is not enough data to recommend actions."]
        else:
            actions = ["No urgent action is needed right now. Keep monitoring the readings."]

    return {
        "aqi": aqi,
        "aqi_category": category,
        "temperature_c": temp,
        "heat_level": heat,
        "summary": f"{sentence1} {sentence2}",
        "actions": actions,
    }


def build_report_text(payload, generated_at):
    """Plain-text version of the ward summary, ready to save as a .txt file."""
    import textwrap

    width = 78

    def wrap(text, indent=""):
        return textwrap.fill(text, width=width, initial_indent=indent, subsequent_indent=indent)

    aqi = "Not available"
    if payload["aqi"] is not None:
        aqi = f"{payload['aqi']:.0f} ({payload['aqi_category']})"
    temp = "Not available"
    if payload["temperature_c"] is not None:
        temp = f"{payload['temperature_c']:.1f} °C ({payload['heat_level']})"
    population = "Not available"
    if payload["population"]:
        population = f"{payload['population']:,} residents"

    lines = [
        "HEAT DOESN'T WAIT - WARD REPORT",
        "=" * 31,
        "",
        f"Ward:        {payload['ward_name'].title()} (Ward {payload['ward_id']})",
        f"Zone:        {payload['zone'] or 'Not available'}",
        f"Population:  {population}",
        f"Generated:   {generated_at}",
        "",
        "CURRENT READINGS",
        "-" * 16,
        f"Air quality (AQI):  {aqi}",
        f"Temperature:        {temp}",
        "",
        "SUMMARY",
        "-" * 7,
        wrap(payload["summary"]),
        "",
        "WHAT NEEDS TO BE DONE",
        "-" * 21,
    ]
    for number, action in enumerate(payload["actions"], start=1):
        label = f"{number}. "
        lines.append(
            textwrap.fill(action, width=width, initial_indent=label,
                          subsequent_indent=" " * len(label))
        )
    lines += ["", "DATA NOTE", "-" * 9, wrap(payload["data_note"]), ""]
    return "\n".join(lines)
