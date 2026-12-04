"""The simulated policy library.

Three short documents, written for this simulation and for no real bank. Their
clause numbers are the `policy_ref` values in the rule set, so an underwriter can
go from a reason on a case to the clause behind it.
"""

from __future__ import annotations

DISCLAIMER = "Simulated document. Written for a lending simulation; not a real bank's policy."

POLICY_LIBRARY: list[dict] = [
    {
        "doc_id": "policy-crop-loan",
        "title": "Crop loan credit policy (simulated)",
        "file": "policy/crop-loan-credit-policy.pdf",
        "clauses": [
            (
                "CP-1.1",
                "Purpose",
                "This policy governs the digital crop loan offered to farmers who already bank with us.",
            ),
            (
                "CP-1.2",
                "Product",
                "The crop loan is short-term credit for cultivating one crop in one season. It is repaid in a single payment after harvest.",
            ),
            (
                "CP-2.1",
                "Consent",
                "No data is pulled from the central KYC registry, a credit bureau, the land records or the crop registry without the applicant's consent for that purpose. Each consent is recorded with its purpose, the kinds of data it covers and the day it expires.",
            ),
            (
                "CP-2.2",
                "KYC for existing customers",
                "The applicant must hold verified KYC with the bank. The name on the central KYC record is compared with the name on the bank's record.",
            ),
            (
                "CP-2.3",
                "Periodic KYC update",
                "KYC is updated at least every two years for high-risk customers, every eight years for medium-risk customers and every ten years for low-risk customers. When the periodic KYC update is overdue, the application goes to an underwriter, who confirms the update before sanction.",
            ),
            (
                "CP-2.4",
                "High-risk customers",
                "An application from a customer rated high risk for KYC is always reviewed by an underwriter.",
            ),
            (
                "CP-2.5",
                "No central KYC record",
                "When the central KYC registry holds no record for the applicant, the applicant is asked for an officially valid document and the application goes to an underwriter.",
            ),
            (
                "CP-2.6",
                "Documents uploaded by the applicant",
                "Every document the applicant uploads is read and compared with the application: the name, the PAN, the land area and, for an asset, the price. A document that does not match sends the application to an underwriter, and a file that cannot be read is checked by eye. An uploaded document never approves a loan by itself.",
            ),
            (
                "CP-3.1",
                "Watchlists",
                "An applicant who matches a sanctions list or the bank's negative list is declined. The digital journey has no override for a watchlist match. The applicant is not told of the match.",
            ),
            (
                "CP-3.2",
                "Write-offs",
                "An applicant with a loan written off at any lender in the last 24 months is declined.",
            ),
            (
                "CP-3.3",
                "Overdue loans with the bank",
                "An applicant with an existing loan at the bank that is more than 90 days overdue is declined.",
            ),
            (
                "CP-3.4",
                "Identity mismatch",
                "Where the name on the central KYC record clearly does not match the bank's record, the application is declined and the customer is asked to correct the record at a branch.",
            ),
            (
                "CP-4.1",
                "Land and crop verification",
                "Land holding is verified from the state land record through the farmer ID. The crop and its area are verified from the crop-sown registry for the season. The verified area is the smallest of the area claimed, the area owned and the area sown.",
            ),
            (
                "CP-4.2",
                "Land in another name",
                "Where the land is recorded in a different name from the applicant, for example a parent's name, an underwriter reviews the case and may accept proof of the right to cultivate.",
            ),
            (
                "CP-4.3",
                "Encumbered land",
                "Where a charge is already recorded on the land, an underwriter reviews the case before any sanction.",
            ),
            (
                "CP-4.4",
                "No farmer ID",
                "Where no farmer ID is linked to the customer, land and crop cannot be verified digitally and the case goes to an underwriter.",
            ),
            (
                "CP-4.5",
                "Crop not in the registry",
                "Where the crop-sown registry does not show the crop for the season, the verified area is zero and an underwriter reviews the case.",
            ),
            (
                "CP-5.1",
                "Limit",
                "The crop component is the district scale of finance for the crop multiplied by the verified area. Ten percent of the crop component is added for household needs and twenty percent for the maintenance of farm assets. The total is rounded down to the nearest thousand rupees. The offer is capped at the limit the verified land supports.",
            ),
            (
                "CP-5.2",
                "Collateral-free limit",
                "Loans up to Rs 2,00,000 are given without collateral or margin. A request above the collateral-free limit needs security and is reviewed by an underwriter.",
            ),
            (
                "CP-5.3",
                "Score bands",
                "The scorecard gives up to 100 points. A credit score of 65 or more is eligible for straight-through approval. A credit score from 40 to 64 is in the review band and goes to an underwriter. A credit score below the cut-off of 40 is declined, unless a data source was unavailable, in which case the case goes to an underwriter.",
            ),
            (
                "CP-5.4",
                "Pricing",
                "The interest rate is 8.5 percent a year for a score of 80 or more, 9.0 percent for a score from 65 to 79, and 9.5 percent otherwise. A one-time processing fee of 0.5 percent applies.",
            ),
            (
                "CP-5.5",
                "Repayment date",
                "Rabi loans fall due on 30 June and kharif loans on 31 January, after harvest. Other loans fall due twelve months from sanction.",
            ),
            (
                "CP-6.1",
                "Unavailable data",
                "If a data source was unavailable or held no record, the journey does not guess and the file is incomplete. A read that fails is tried again before it is given up. The case goes to an underwriter with the gap named. No limit is computed from missing land or crop data.",
            ),
            (
                "CP-6.2",
                "Asking the applicant",
                "Where a record is missing, the applicant is asked for the document that would fill it, and may ask for the records to be read again. A document sent by the applicant is not verified data: it does not change the decision, and an underwriter checks it before sanction.",
            ),
            (
                "CP-7.1",
                "Key Fact Statement",
                "Before accepting, the borrower receives a Key Fact Statement showing the amount, the interest rate, the annual percentage rate, the fees, the repayment date and the cooling-off period.",
            ),
            (
                "CP-7.2",
                "Cooling-off",
                "The borrower may cancel within three days by repaying the principal and the interest for the days used, with no penalty.",
            ),
            (
                "CP-7.3",
                "Disbursal",
                "The loan is paid only into the borrower's own account with the bank, never to a third party.",
            ),
            (
                "CP-7.4",
                "Limit changes",
                "A credit limit is never increased automatically. Each increase needs the borrower's own request.",
            ),
            (
                "CP-8.1",
                "Underwriter review",
                "Every case outside the straight-through lane is decided by a named underwriter. The underwriter sees the credit memo, the facts, the rules that fired and the complete audit trail before approving or rejecting.",
            ),
            (
                "CP-8.2",
                "Audit trail",
                "Every step, tool call, consent, decision and review is written to an append-only audit log. Records are chained by hash, so a change to any record can be detected.",
            ),
            (
                "CP-8.3",
                "Declines",
                "A declined applicant is told the main reasons in plain language and may ask for a review by a person.",
            ),
        ],
    },
    {
        "doc_id": "policy-kyc-consent",
        "title": "KYC and consent procedure note (simulated)",
        "file": "policy/kyc-and-consent-procedure.pdf",
        "clauses": [
            (
                "KC-1",
                "Identity sources",
                "For an existing customer the journey relies on the KYC the bank already holds, and fetches the central KYC record with the customer's consent to compare the two.",
            ),
            (
                "KC-2",
                "New customers",
                "A new customer needs full KYC before any loan. Remote KYC is a live video call run by a trained bank official, and the account becomes operational only after concurrent audit. New customers are outside this journey.",
            ),
            (
                "KC-3",
                "Consent record",
                "A consent names its purpose and the kinds of data it covers, is valid for 30 days and can be withdrawn by the customer. A tool that needs consent is not called without a consent that covers its kind of data.",
            ),
            (
                "KC-4",
                "Screening",
                "Every applicant is screened against sanctions lists and the bank's negative list at each application.",
            ),
            (
                "KC-5",
                "Data minimisation",
                "The journey collects only the fields it needs, and identifiers such as PAN and mobile number are masked in the audit log.",
            ),
        ],
    },
    {
        "doc_id": "policy-farm-mechanisation",
        "title": "Tractor and farm equipment loan policy (simulated)",
        "file": "policy/farm-mechanisation-loan-policy.pdf",
        "clauses": [
            (
                "FM-1.1",
                "Purpose",
                "This policy governs term loans to farmers for a tractor, a power tiller, a harvester or another farm machine, bought new from an authorised dealer.",
            ),
            (
                "FM-2.1",
                "Application",
                "The applicant states the make and model, the dealer and the price, and uploads the dealer's quotation with their PAN, a masked Aadhaar and the record of rights for their land.",
            ),
            (
                "FM-2.2",
                "Dealer quotation",
                "The price on the dealer's quotation must agree with the price in the application within five per cent, and the quotation must be in the applicant's name. A missing or differing quotation sends the application to an underwriter, who may ask for a fresh one.",
            ),
            (
                "FM-3.1",
                "Land holding",
                "A tractor loan normally needs at least two acres of land held by the applicant, so the machine can be used and earn. A smaller holding is referred to an underwriter, who may accept custom hiring income as support.",
            ),
            (
                "FM-3.2",
                "Land record",
                "The land must be recorded in the applicant's name, or the applicant must show their right to farm it. The land record is read from the state's land-records system with the applicant's consent.",
            ),
            (
                "FM-3.3",
                "Encumbrance",
                "Land with a charge already recorded is referred to an underwriter.",
            ),
            (
                "FM-4.1",
                "Repayment",
                "The loan is repaid in instalments over up to seven years. Interest is charged on the reducing balance.",
            ),
            (
                "FM-4.2",
                "Instalments timed to harvests",
                "Where the applicant's account shows seasonal income, instalments are half-yearly and fall in the month after the busiest month of the year, and six months later, so each payment follows the money coming in.",
            ),
            (
                "FM-4.3",
                "Monthly instalments",
                "Where income arrives evenly through the year, or there is no account history to time payments to, instalments are monthly.",
            ),
            (
                "FM-5.1",
                "Limit",
                "The bank lends up to eighty-five per cent of the price; the applicant pays the rest as margin. The loan is also limited to what thirty-five per cent of the applicant's yearly account inflows can repay over the tenor. The lower of the two is the eligible limit.",
            ),
            (
                "FM-5.2",
                "Security",
                "The tractor is hypothecated to the bank. A loan above ten lakh rupees needs further security and an underwriter's approval.",
            ),
            (
                "FM-5.3",
                "Pricing",
                "The interest rate follows the credit score of the application: 9.5 per cent a year from a score of 80, 10.25 per cent from 65, and 11 per cent below.",
            ),
        ],
    },
    {
        "doc_id": "policy-stp-controls",
        "title": "Straight-through processing controls (simulated)",
        "file": "policy/straight-through-controls.pdf",
        "clauses": [
            (
                "ST-1",
                "Fixed decision path",
                "The credit decision and every step that moves money are fixed steps of the journey. No language model approves or declines a loan.",
            ),
            (
                "ST-2",
                "Tool access",
                "Agents may call read-only tools. Tools that write, such as booking a loan or disbursing it, are called only by fixed steps. Each MCP server may call only its own family of service-bus services.",
            ),
            (
                "ST-3",
                "Fallback",
                "When a data rail is down or a tool fails, the case leaves the straight-through lane and goes to an underwriter.",
            ),
            (
                "ST-4",
                "Safe retries",
                "Booking is keyed by the case and disbursal by the loan, so repeating either call cannot book or pay twice.",
            ),
        ],
    },
]
