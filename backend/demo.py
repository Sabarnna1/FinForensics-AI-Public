import numpy as np

from .models import CompanyCase

PROFILES = [
    ("VANTARA", "Vantara Infrastructure", "Listed", "Infrastructure", (1240, 166, 16, 402, 320, 800, 1740, 1050), (1000, 100, 92, 240, 215, 650, 1420, 725)),
    ("NOVA", "Nova Mobility Systems", "IPO", "Automotive", (880, 108, 36, 260, 124, 570, 1040, 418), (710, 65, 55, 162, 104, 485, 914, 360)),
    ("ARCLINE", "Arcline Consumer Brands", "Listed", "Consumer goods", (655, 89, 54, 126, 181, 384, 650, 204), (530, 71, 63, 100, 112, 327, 560, 192)),
    ("MERIDIAN", "Meridian Cloud Services", "IPO", "Technology", (370, 60, 43, 101, 0, 222, 425, 205), (315, 45, 44, 71, 0, 192, 381, 156)),
    ("SURYAFORGE", "SuryaForge Industries", "Listed", "Industrials", (959, 106, 109, 123, 158, 672, 1150, 384), (872, 93, 89, 115, 145, 621, 1041, 347)),
    ("NEELKANTH", "Neelkanth BioMaterials", "IPO", "Specialty materials", (250, 28, 31, 46, 45, 171, 360, 115), (214, 23, 26, 37, 42, 146, 301, 112)),
]


def demo_cases():
    fields = ("revenue", "profit", "operating_cash_flow", "receivables", "inventory", "cost_of_sales", "total_assets", "debt")
    rng = np.random.default_rng(37)
    cases = []
    for index, (symbol, company, universe, sector, latest, previous) in enumerate(PROFILES):
        rows = []
        depth = (3, 3, 15, 7, 10, 5)[index]
        historical = [tuple(round(value * .87 ** offset, 2) for value in previous) for offset in range(1, depth - 1)]
        for year, values in zip(range(2026, 2026 - depth, -1), (latest, previous, *historical)):
            revenue, profit, _, receivables, inventory, cost, assets, debt = values
            sga = round(revenue * (.14 if index != 0 or year != 2026 else .10), 2)
            finance = round(debt * .05, 2)
            amounts = {
                **dict(zip(fields, values)), "continuing_profit": profit, "sga": sga, "finance_cost": finance,
                "total_expenses": cost + sga + finance, "depreciation": round(assets * .045, 2),
                "current_assets": max(receivables + inventory, round(assets * .32, 2)), "ppe": round(assets * .28, 2),
                "cwip": round(assets * .03, 2), "intangibles": round(assets * .08, 2),
                "noncurrent_investments": round(assets * .12, 2), "current_liabilities": round(assets * .20, 2),
                "long_term_debt": round(debt * .75, 2), "short_term_debt": round(debt * .25, 2),
                "equity": round(assets - debt - assets * .08, 2)
            }
            rows.append({"fiscal_year": year, "basis": "Consolidated",
                         "source": f"Synthetic teaching data · fiscal year ending March {year}", "amounts": amounts})
        digits = np.round(10 ** rng.uniform(0, 4, 290), 2).tolist()
        if index == 0:
            digits += (2.2 * 10 ** rng.integers(0, 4, 145).astype(float)).tolist()
        annual = [{"fiscal_year": year, "basis": "Consolidated", "currency": "INR", "unit": "crores",
                   "name": f"Synthetic FY{year} postings", "source": "Generated annual demonstration population",
                   "eligible": True, "population": "Synthetic ledger", "independent_across_years": True,
                   "values": population} for year, population in ((2026, digits), (2025, np.round(10 ** rng.uniform(0, 4, 320), 2).tolist()))]
        cases.append(CompanyCase(company=company, symbol=symbol, universe=universe, sector=sector, statements=rows, samples=annual,
                                 sample={"name": "Synthetic ledger amounts", "source": "Generated demonstration population",
                                         "eligible": True, "values": digits}))
    return cases
