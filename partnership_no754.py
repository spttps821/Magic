"""
§1374 BIG Tax Computation — spec v10.7 Section 4.3 Step 7.

This is the most complex computation in the engine. The §1374 BIG tax applies
when an S corp target was formerly a C corp and is within the 5-year recognition
period. It computes entity-level tax on built-in gains.

Full chain:
  1. Per-asset RBIG/RBIL determination
  2. Pre-limitation amount (PLA) with prior-year carryover
  3. Three-part limitation (TI, NUBIG, PLA)
  4. Character allocation (ratable factor)
  5. §382 interaction → available NOL
  6. NOL offset (pro rata across characters)
  7. CL offset (capital component only)
  8. Final netting (signed ordinary + capital, floor to zero)
  9. Tax at §11 rate (21%)
  10. §39 credit offset

Authority: §1374; Reg. §1.1374-1 through -6; §382(h)(1)(A); Notice 2003-65
"""
from dataclasses import dataclass, field
from decimal import Decimal

from app.shared.decimal_utils import ZERO, ONE, to_decimal


@dataclass
class BIGTaxResult:
    """Complete §1374 BIG tax computation output."""
    # Pre-limitation
    gross_rbig: Decimal = ZERO
    gross_rbil: Decimal = ZERO
    prior_year_carryover: Decimal = ZERO
    prior_year_carryover_ordinary: Decimal = ZERO
    prior_year_carryover_capital: Decimal = ZERO
    pre_limitation_amount: Decimal = ZERO

    # Three-part limitation
    taxable_income_limit: Decimal = ZERO
    nubig_limit: Decimal = ZERO
    nrbig: Decimal = ZERO
    binding_constraint: str = ""  # "pla", "taxable_income", "nubig"

    # Character allocation
    ratable_factor: Decimal = ONE
    ordinary_share: Decimal = ZERO
    capital_share: Decimal = ZERO

    # NOL offset
    available_nol: Decimal = ZERO
    nol_used: Decimal = ZERO
    ordinary_after_nol: Decimal = ZERO
    capital_after_nol: Decimal = ZERO

    # CL offset
    cl_offset: Decimal = ZERO
    capital_after_cl: Decimal = ZERO

    # Final result
    nrbig_after_all_offsets: Decimal = ZERO
    tentative_big_tax: Decimal = ZERO
    credit_offset: Decimal = ZERO
    big_tax: Decimal = ZERO

    # Carryover to next year
    rbig_carryover: Decimal = ZERO

    # §382 detail
    section_382_applied: bool = False
    expanded_382_limit: Decimal = ZERO

    warnings: list[str] = field(default_factory=list)


def compute_1374_big_tax(
    # Current-year RBIG/RBIL by character
    ordinary_rbig: Decimal = ZERO,
    capital_rbig: Decimal = ZERO,
    ordinary_rbil: Decimal = ZERO,
    capital_rbil: Decimal = ZERO,
    # Prior-year carryover (retains character)
    prior_year_carryover_ordinary: Decimal = ZERO,
    prior_year_carryover_capital: Decimal = ZERO,
    # Three-part limitation inputs
    taxable_income_as_c_corp: Decimal = ZERO,
    nubig_at_election: Decimal = ZERO,
    cumulative_prior_nrbig: Decimal = ZERO,
    # Offset inputs
    c_corp_nol: Decimal = ZERO,
    c_corp_cl: Decimal = ZERO,
    c_corp_credits: Decimal = ZERO,
    # §382 inputs
    section_382_applies: bool = False,
    section_382_limitation: Decimal = ZERO,
    section_382_nubig: Decimal = ZERO,
    # Rate
    tax_rate: Decimal = Decimal("0.21"),
) -> BIGTaxResult:
    """
    Compute §1374 BIG tax per spec Section 4.3 Step 7 pseudocode.

    This function implements the EXACT algorithm from the spec, including:
    - Signed character items throughout (never absolute values)
    - Ratable factor applied to all items uniformly
    - NOL offset pro rata across characters
    - CL offset only against positive capital
    - Final netting with floor to zero
    - Credit offset against tentative tax
    """
    result = BIGTaxResult()
    result.prior_year_carryover_ordinary = prior_year_carryover_ordinary
    result.prior_year_carryover_capital = prior_year_carryover_capital

    # -----------------------------------------------------------------------
    # Step 1: Pre-limitation amount
    # PLA = GROSS_RBIG - GROSS_RBIL + PRIOR_YEAR_CARRYOVER
    # -----------------------------------------------------------------------
    result.gross_rbig = ordinary_rbig + capital_rbig
    result.gross_rbil = ordinary_rbil + capital_rbil
    result.prior_year_carryover = prior_year_carryover_ordinary + prior_year_carryover_capital

    result.pre_limitation_amount = (
        result.gross_rbig - result.gross_rbil + result.prior_year_carryover
    )

    if result.pre_limitation_amount <= ZERO:
        # No BIG tax if PLA is zero or negative
        return result

    # -----------------------------------------------------------------------
    # Step 2: Three-part limitation
    # NRBIG = min(PLA, TI_limit, NUBIG_limit)
    # -----------------------------------------------------------------------
    result.taxable_income_limit = taxable_income_as_c_corp
    result.nubig_limit = nubig_at_election - cumulative_prior_nrbig

    pla = result.pre_limitation_amount
    ti = result.taxable_income_limit
    nubig = result.nubig_limit

    result.nrbig = min(pla, ti, nubig)

    # Determine which constraint binds
    if result.nrbig == pla:
        result.binding_constraint = "pla"
    elif result.nrbig == ti:
        result.binding_constraint = "taxable_income"
    else:
        result.binding_constraint = "nubig"

    if result.nrbig <= ZERO:
        return result

    # -----------------------------------------------------------------------
    # Step 3: Character allocation (ratable factor)
    # Per Reg. §1.1374-2(b): each SIGNED item × (NRBIG / PLA)
    # -----------------------------------------------------------------------
    # Net character items INCLUDING prior-year carryover
    net_ordinary = ordinary_rbig - ordinary_rbil + prior_year_carryover_ordinary
    net_capital = capital_rbig - capital_rbil + prior_year_carryover_capital

    if pla != result.nrbig:
        # Limitation reduced PLA — apply ratable factor
        result.ratable_factor = result.nrbig / pla
        result.ordinary_share = net_ordinary * result.ratable_factor
        result.capital_share = net_capital * result.ratable_factor
    else:
        # No limitation — full amounts
        result.ratable_factor = ONE
        result.ordinary_share = net_ordinary
        result.capital_share = net_capital

    # -----------------------------------------------------------------------
    # Step 4: RBIG carryover (Reg. §1.1374-2(c))
    # Carryover ONLY when TI limitation binds
    # -----------------------------------------------------------------------
    if (result.binding_constraint == "taxable_income"
            and pla > ti):
        result.rbig_carryover = pla - ti
    else:
        result.rbig_carryover = ZERO

    # -----------------------------------------------------------------------
    # Step 5: §382 interaction — compute available NOL
    # -----------------------------------------------------------------------
    if section_382_applies and section_382_limitation > ZERO:
        result.section_382_applied = True
        # Use GROSS RBIG (actual RBIG, not §1374-capped NRBIG) for §382(h) expansion
        rbig_for_382 = result.gross_rbig
        remaining_382_nubig = section_382_nubig  # §382 NUBIG, distinct from §1374 NUBIG
        expansion = min(rbig_for_382, remaining_382_nubig)
        result.expanded_382_limit = section_382_limitation + expansion
        result.available_nol = min(c_corp_nol, result.expanded_382_limit)
    else:
        result.available_nol = c_corp_nol

    # -----------------------------------------------------------------------
    # Step 6: NOL offset — reduces both ordinary and capital pro rata
    # -----------------------------------------------------------------------
    if result.nrbig > ZERO and result.available_nol > ZERO:
        result.nol_used = min(result.available_nol, result.nrbig)
        nol_factor = ONE - (result.nol_used / result.nrbig)
        result.ordinary_after_nol = result.ordinary_share * nol_factor
        result.capital_after_nol = result.capital_share * nol_factor
    else:
        result.nol_used = ZERO
        result.ordinary_after_nol = result.ordinary_share
        result.capital_after_nol = result.capital_share

    # -----------------------------------------------------------------------
    # Step 7: CL offset — only against POSITIVE capital component
    # If capital is already negative, CL does NOT apply
    # -----------------------------------------------------------------------
    if result.capital_after_nol > ZERO and c_corp_cl > ZERO:
        result.cl_offset = min(c_corp_cl, result.capital_after_nol)
    else:
        result.cl_offset = ZERO
    result.capital_after_cl = result.capital_after_nol - result.cl_offset

    # -----------------------------------------------------------------------
    # Step 8: Final netting — signed ordinary + capital, floor to zero
    # CRITICAL: Do NOT floor ordinary or capital separately
    # -----------------------------------------------------------------------
    result.nrbig_after_all_offsets = max(
        ZERO, result.ordinary_after_nol + result.capital_after_cl
    )

    # -----------------------------------------------------------------------
    # Step 9: Tax at §11 rate
    # -----------------------------------------------------------------------
    result.tentative_big_tax = result.nrbig_after_all_offsets * tax_rate

    # -----------------------------------------------------------------------
    # Step 10: §39 credit offset (business credits only, no FTCs)
    # -----------------------------------------------------------------------
    result.credit_offset = min(c_corp_credits, result.tentative_big_tax)
    result.big_tax = max(ZERO, result.tentative_big_tax - result.credit_offset)

    return result


def final_net_rbig(ordinary_after_nol: Decimal, capital_after_cl: Decimal) -> Decimal:
    """
    Final signed-netting step per Reg. §1.1374-2(b).

    CRITICAL: Do NOT floor ordinary or capital separately.
    Signed values net first, THEN floor to zero.

    Exposed as a testable helper for RT-3 exact fixture.
    """
    return max(ZERO, ordinary_after_nol + capital_after_cl)
