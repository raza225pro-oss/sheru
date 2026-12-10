"""Market lists for the private signal bot."""

OTC_PAIRS = [
    "USD/PKR (OTC)",
    "USD/IDR (OTC)",
    "USD/BDT (OTC)",
    "USD/INR (OTC)",
    "USD/PHP (OTC)",
    "USD/EGP (OTC)",
    "USD/NGN (OTC)",
    "USD/BRL (OTC)",
    "USD/MXN (OTC)",
    "USD/ZAR (OTC)",
    "USD/ARS (OTC)",
    "USD/COP (OTC)",
    "USD/TRY (OTC)",
    "EUR/USD (OTC)",
    "GBP/USD (OTC)",
    "USD/JPY (OTC)",
    "AUD/USD (OTC)",
    "USD/CAD (OTC)",
    "USD/CHF (OTC)",
    "NZD/USD (OTC)",
    "EUR/GBP (OTC)",
    "EUR/JPY (OTC)",
    "GBP/JPY (OTC)",
    "AUD/JPY (OTC)",
]

LIVE_PAIRS = [
    "EUR/USD",
    "GBP/USD",
    "USD/JPY",
    "AUD/USD",
    "USD/CAD",
    "USD/CHF",
    "NZD/USD",
    "EUR/GBP",
    "EUR/JPY",
    "GBP/JPY",
    "AUD/JPY",
    "EUR/AUD",
    "EUR/CAD",
    "GBP/AUD",
    "GBP/CAD",
    "GBP/CHF",
    "AUD/CAD",
    "USD/PKR",
]

MARKETS = {
    "otc": OTC_PAIRS,
    "live": LIVE_PAIRS,
}

MARKET_LABELS = {
    "otc": "OTC",
    "live": "Live",
}
