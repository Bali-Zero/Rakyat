/**
 * Visa Oracle v2 — EN/ID copy dictionary.
 *
 * Deliberately NOT the global `src/i18n` provider (spec item 30 — avoids
 * the I18nProvider lint chain; this route is a standalone experience).
 * EN is the canonical key set; `id` is typed `Record<Keys, string>` so a
 * missing/extra key in Indonesian is a TypeScript error at build time
 * (`i18n.test.ts` re-checks this at runtime as defense-in-depth).
 *
 * ID register (design doc §3/§4): body-first, warm-formal, "Anda" never
 * "kamu", Imigrasi's own terminology natively — not machine-translated.
 */
import type { Language } from "./flow";

const en = {
  "framing.title": "A map, not an application",
  "framing.body":
    "Answer honestly, including “I don’t know.” Nothing here is filed; your answers decide which questions come next and which visas fit.",
  "framing.cta": "Start",

  "q.in_indonesia": "Are you in Indonesia right now?",
  "q.in_indonesia.hint": "This decides which questions matter next.",
  "q.in_indonesia.opt.yes": "Yes, I’m here",
  "q.in_indonesia.opt.no": "No, I’m planning ahead",
  "why.in_indonesia":
    "Where you are now decides which questions come next and which options can apply to you.",

  "q.permit_expiry": "When does your current stay permit expire?",
  "q.permit_expiry.hint":
    "The date on your visa or ITAS/KITAS — not your passport.",
  "q.permit_expiry.label": "Expiry date",
  "why.permit_expiry":
    "We need the actual date to see how much time you have left. It can change which questions come next.",
  "q.current_status_code": "What code appears on your current stay permit?",
  "q.current_status_code.hint":
    "Enter the exact printed code. Use Not sure rather than translating a permit name.",
  "q.current_status_code.label": "Current permit code",
  "q.current_status_code.opt.A1": "A1",
  "q.current_status_code.opt.B1": "B1 — tourist visa on arrival (VOA or e-VOA)",
  "q.current_status_code.opt.C1": "C1",
  "q.current_status_code.opt.C2": "C2",
  "q.current_status_code.opt.C6": "C6",
  "q.current_status_code.opt.ITK_FROM_BVK":
    "Visit stay permit (ITK) from visa-free entry (BVK)",
  "q.current_status_code.opt.ITK_FROM_VISIT_C":
    "Visit stay permit (ITK) from a C visa",
  "q.current_status_code.opt.ITK_FROM_VISIT_D":
    "Visit stay permit (ITK) from a D visa",
  "q.current_status_code.opt.ITK_PERALIHAN": "ITK Peralihan",
  "q.current_status_code.opt.other": "Another code — ask a Bali Zero advisor",
  "why.current_status_code":
    "We use the code exactly as printed on your permit. We never guess it from the permit’s name.",
  "q.holds_stay_permit":
    "Do you currently hold a limited or permanent stay permit (KITAS / KITAP)?",
  "why.holds_stay_permit":
    "Your answer decides which questions about your current permit come next.",
  "q.stay_permit_code": "Which code is printed on your permit?",
  "q.stay_permit_code.hint":
    "Enter the exact code from your card. Use Not sure rather than guessing.",
  "q.stay_permit_code.opt.E23": "E23 — Working Visa",
  "q.stay_permit_code.opt.E23U":
    "E23U — Working Visa — Foreign Diplomat House Assistant",
  "q.stay_permit_code.opt.E23V":
    "E23V — Working Visa — Trade and Economic Office",
  "q.stay_permit_code.opt.E28A": "E28A — Investor Visa",
  "q.stay_permit_code.opt.E28B":
    "E28B — Investor Golden Visa — Company Establishment",
  "q.stay_permit_code.opt.E28C": "E28C — Investor Golden Visa — Capital Market",
  "q.stay_permit_code.opt.E28D":
    "E28D — Investor Golden Visa — Branch or Subsidiary",
  "q.stay_permit_code.opt.E28F":
    "E28F — Investor Golden Visa — Branch or Subsidiary in the New Capital (IKN)",
  "q.stay_permit_code.opt.E30": "E30 — Education Visa",
  "q.stay_permit_code.opt.E30A": "E30A — Primary/Secondary Education Visa",
  "q.stay_permit_code.opt.E30B": "E30B — Higher Education Visa",
  "q.stay_permit_code.opt.E30E": "E30E — SEZ Education Visa",
  "q.stay_permit_code.opt.E30F": "E30F — Student Exchange Visa",
  "q.stay_permit_code.opt.E31A":
    "E31A — Family Visa — Spouse of Indonesian Citizen",
  "q.stay_permit_code.opt.E31B":
    "E31B — Family Visa — Spouse of ITAS/ITAP Holder",
  "q.stay_permit_code.opt.E31C":
    "E31C — Family Visa — Child of Legal Mixed Marriage",
  "q.stay_permit_code.opt.E31D":
    "E31D — Family Visa — Stepchild of Foreigner in Legal Mixed Marriage",
  "q.stay_permit_code.opt.E31E":
    "E31E — Family Visa — Child of ITAS/ITAP Holder",
  "q.stay_permit_code.opt.E31F":
    "E31F — Family Visa — Child of Indonesian Citizen Parent",
  "q.stay_permit_code.opt.E31G":
    "E31G — Family Visa — Parent of Indonesian Citizen Child",
  "q.stay_permit_code.opt.E31H":
    "E31H — Family Visa — Parent of Child ITAS/ITAP Holder",
  "q.stay_permit_code.opt.E31J":
    "E31J — Family Visa — Child Joining Sibling ITAS/ITAP Holder",
  "q.stay_permit_code.opt.E33": "E33 — Second Home Visa",
  "q.stay_permit_code.opt.E33A":
    "E33A — Second Home Visa — Special-Expertise Government Invitation",
  "q.stay_permit_code.opt.E33B":
    "E33B — Second Home Golden Visa — Special-Expertise Collaboration",
  "q.stay_permit_code.opt.E33C":
    "E33C — Second Home Golden Visa — World-Figure Government Invitation",
  "q.stay_permit_code.opt.E33E":
    "E33E — Second Home Golden Visa — Elderly 5-Year",
  "q.stay_permit_code.opt.E33F": "E33F — Second Home Visa — Elderly 1-Year",
  "q.stay_permit_code.opt.E33G": "E33G — Second Home Visa — Remote Worker",
  "why.stay_permit_code":
    "We use the code exactly as printed on your permit. We never guess it from the permit’s name.",

  "q.renewal_paid": "Have you paid for the renewal of this stay permit?",
  "q.renewal_paid.hint":
    "Answer about payment, not paperwork — this is separate from whether the renewal has been submitted.",
  "why.renewal_paid":
    "A renewal counts as filed once payment has been made, not once documents are submitted — a renewal-in-process holder stays on the permit they extended, the same as anyone else with an active permit.",

  "q.overstay_days": "How many overstay days are active right now?",
  "q.overstay_days.hint":
    "Enter 0 if there is no active overstay. Do not include past overstay history here.",
  "q.overstay_days.label": "Current overstay",
  "why.overstay_days":
    "Days of overstay are asked separately because they weigh heavily on what is possible. We never work them out from the expiry date.",
  "q.wants_onshore_conversion":
    "Are you asking to change status without leaving Indonesia?",
  "q.wants_onshore_conversion.hint":
    "Answer about your intended process, not whether it will be approved.",
  // Offshore wording (adversarial review 2026-09-06, finding 9). The same
  // question, asked of someone who is not in Indonesia yet: put in the
  // present tense it reads as a claim about a country they have not
  // reached. The fact sent to the engine is identical either way.
  "q.wants_onshore_conversion.offshore":
    "Once in Indonesia, do you plan to switch to a different permit without leaving the country?",
  "q.wants_onshore_conversion.offshore.hint":
    "Answer about the process you intend to follow after you arrive, not whether it will be approved.",
  "why.wants_onshore_conversion":
    "Your yes or no tells us how you plan to proceed. It can change the questions that follow and exclude a visa that cannot be converted inside Indonesia.",
  "q.application_channel":
    "Which application channel are you actually pursuing?",
  "q.application_channel.hint":
    "Choose only a channel already confirmed for your case, or use Not sure.",
  "q.application_channel.opt.OFFSHORE": "Apply after leaving Indonesia",
  "q.application_channel.opt.ONSHORE_CONVERSION": "Onshore status conversion",
  "q.application_channel.opt.STATUS_BRIDGING": "Status bridging process",
  "why.application_channel":
    "We use the channel you choose as it is. We never assign one from your dates.",
  "q.application_channel.conflict":
    "That channel doesn’t match your earlier answer about changing status without leaving Indonesia. Go back and correct one of the two answers — we won’t guess which one is right.",

  "q.nationalities": "Which nationalities appear on your passports?",
  "q.nationalities.hint": "Choose each passport country.",
  "q.nationalities.label": "Passport countries",
  "why.nationalities":
    "Nationality is checked exactly as you give it. Several nationalities are kept separate and never guessed.",
  "q.birth_date": "What is your date of birth?",
  "q.birth_date.hint":
    "Your date of birth is checked against visa age limits and tells us whether to ask about a parent or guardian.",
  "q.birth_date.label": "Date of birth",
  "why.birth_date":
    "Some visas have age limits. We check your age against them.",
  "q.guardian_consent":
    "Is a parent or legal guardian filling this in with you?",
  "q.guardian_consent.help":
    "We ask because the applicant is under 18. We record only your answer to this question — no name, no document, no contact details.",
  "why.guardian_consent":
    "The date of birth shows an applicant under 18, so we ask whether a parent or legal guardian is present. Without one, this tool names no visa.",
  "q.retirement_age_notice":
    "The retirement visa routes checked here require applicants to be at least 55. Based on the date of birth you entered, you are under 55.",
  "q.retirement_age_notice.hint":
    "You turn 55 on {{date}}. You can still go on and see the formal result, or look at another route.",
  "q.retirement_age_notice.other_routes": "Other options",
  "q.retirement_age_notice.opt.continue": "Continue to the formal result",
  "q.retirement_age_notice.opt.second_home": "Look at Second Home",
  "q.retirement_age_notice.opt.change": "Change my answers",

  "lane.expired.notice":
    "Your permit has already expired. We will still check your options; please talk to a Bali Zero advisor about your next step.",
  "lane.urgent.notice":
    "Your permit expires today or within the next two days. We will still check your options, but please contact a Bali Zero advisor today.",
  "lane.bridging.notice":
    "The date you entered is within seven days. We will still check your options; talk to a Bali Zero advisor soon about your next step.",
  "lane.extend.notice":
    "You have time to compare Extend and Convert side by side.",
  "lane.planning.notice": "Plenty of runway — this is planning, not urgency.",

  "q.category": "What brings you to Indonesia?",
  "q.category.hint": "Pick the closest fit — you can refine it next.",
  // ENDING-ROUND E10: watershed WhyWeAsk sentence — same meaning, plainer.
  "why.category":
    "Your direction decides which questions come next and which visas can fit your plan.",
  "q.category.opt.tourism": "Tourism & short visit",
  "q.category.opt.business": "Business (no work)",
  "q.category.opt.work": "Work & employment",
  "q.category.opt.invest": "Invest & golden",
  "q.category.opt.remote": "Remote worker",
  "q.category.opt.family": "Family & marriage",
  "q.category.opt.retirement": "Retirement",
  "q.category.opt.second_home": "Second Home",
  "q.category.opt.study": "Study",
  "q.category.opt.diaspora": "Diaspora & ex-WNI",
  "q.category.opt.other": "Volunteering or another activity",

  "q.boolean.yes": "Yes",
  "q.boolean.no": "No",
  "q.boolean.check_evidence": "I need to check",
  "outcome.family_initial_title": "Initial visa application",
  "outcome.family_change_title": "Changing your stay permit in Indonesia",
  "outcome.family_change_check":
    "Ask Immigration whether you can change your visit stay permit (ITK) to a limited stay permit (ITAS) and which family documents you need.",
  "outcome.family_change_source":
    "Check the change of status requirements on the Immigration website",
  "outcome.family_method_title": "Check how to apply",
  "outcome.family_method_check":
    "Tell Immigration which permit you hold. Ask which application process and family documents apply to you.",
  "outcome.family_filing_statement":
    "Before applying, prepare three months of bank statements showing at least USD 2,000 in your name or your sponsor’s.",
  "outcome.family_filing_child":
    "Immigration also requests the parents’ marriage certificate or marriage book.",
  "outcome.family_filing_parent":
    "Immigration also requests a birth certificate showing the relationship to your child.",
  "outcome.family_filing_source":
    "Read the document requirements on the Immigration website",
  "outcome.check_foreign_agreement":
    "Check the employment agreement for the name of the employer and its country of registration. You can update your answer after checking it.",
  "outcome.check_golden_permit":
    "Ask your family member to check the permit or its approval letter for Golden Visa status. You can update your answer after checking it.",
  "q.boolean.not_applicable": "Not applicable",
  "q.trip_scope": "Is this your only purpose for the trip?",
  "q.trip_scope.hint":
    "Choose multiple if work, family, study, business, or another purpose overlaps.",
  "q.trip_scope.opt.single": "Yes — one main purpose",
  "q.trip_scope.opt.multiple": "No — two or more purposes overlap",
  "why.trip_scope":
    "If your purposes overlap, your result notes it so you can go through them with a Bali Zero advisor.",
  "q.entry_pattern": "How do you expect to enter Indonesia?",
  "q.entry_pattern.hint": "Choose the pattern you are actually planning.",
  "q.entry_pattern.opt.SINGLE": "One entry",
  "q.entry_pattern.opt.MULTIPLE": "More than one entry",
  "why.entry_pattern":
    "We use your choice of single or multiple entry exactly as selected.",

  "q.sponsor_category": "Who sponsors your stay in Indonesia?",
  "q.sponsor_category.work": "Who would sponsor your work in Indonesia?",
  "q.sponsor_category.work.hint":
    "Choose the person or organisation that would act as your work sponsor.",
  "q.sponsor_category.hint":
    "Choose the party that provides or backs your permit, not who pays your day-to-day bills.",
  "q.sponsor_category.opt.NONE": "No sponsor — I qualify on my own",
  "q.sponsor_category.opt.INDIVIDUAL":
    "My spouse, another relative or a personal sponsor",
  "q.sponsor_category.opt.EMPLOYER": "An employer — a company in Indonesia",
  "q.sponsor_category.opt.EDUCATION": "An educational institution",
  "q.sponsor_category.opt.INVESTMENT": "An investment or company I own",
  "q.sponsor_category.opt.GOVERNMENT": "A government body",
  "why.sponsor_category":
    "Who sponsors you can decide which follow-up questions we ask and which visas fit your situation.",

  "q.sponsor_government_invitation":
    "Do you hold a written invitation from an Indonesian central-government body, issued to you for your special expertise?",
  "q.sponsor_government_invitation.hint":
    "Answer no if the invitation is not in writing yet, or does not come from an Indonesian central-government body.",
  "why.sponsor_government_invitation":
    "Only your yes or no about a government invitation is used here.",
  "q.sponsor_government_collaboration":
    "Do you have a confirmed collaboration commitment with an Indonesian government body or institution, based on your special expertise?",
  "q.sponsor_government_collaboration.hint":
    "A discussion or a proposal that is not confirmed yet counts as no.",
  "why.sponsor_government_collaboration":
    "Only your yes or no about a confirmed government collaboration is used here.",
  "q.sponsor_world_figure_invitation":
    "Do you have an invitation letter from an Indonesian central-government agency inviting you as a world figure — a person of international standing?",
  "q.sponsor_world_figure_invitation.hint":
    "Answer yes only if the invitation letter is from an Indonesian central-government agency and invites you in that capacity.",
  "why.sponsor_world_figure_invitation":
    "Only your yes or no about a world-figure invitation is used here.",
  // One clause, not two: the wire fact `sponsor.diplomatic_household` is a
  // single boolean, and the earlier wording ("Is your employer a foreign
  // diplomat posted in Indonesia, AND is the role in that diplomat's
  // household?") asked the visitor to answer two things at once — a person who
  // works for a diplomat's embassy rather than the household could read either
  // half as the question (council round 6, council/journal.jsonl).
  "q.sponsor_diplomatic_household":
    "Is this a role in the household of a foreign diplomat posted in Indonesia?",
  "q.sponsor_diplomatic_household.hint":
    "Answer no if you would work for anyone other than the diplomat's own household.",
  "why.sponsor_diplomatic_household":
    "Only your yes or no about a diplomatic household role is used here.",
  "q.sponsor_trade_office":
    "Is your sponsor a foreign trade or economic representative office in Indonesia?",
  "q.sponsor_trade_office.hint":
    "Answer no if your sponsor is any other kind of organisation.",
  "why.sponsor_trade_office":
    "Only your yes or no about the sponsor being a trade office is used here.",
  "q.business_activity": "What will you mainly do on the business trip?",
  "q.business_activity.hint":
    "Describe the activity, not a visa name. Meetings, negotiation, conferences and exploring investment can be assessed here; training or another activity needs a Bali Zero advisor.",
  "q.business_activity.opt.meetings": "Business meetings or inspecting goods",
  "q.business_activity.opt.negotiation": "Negotiation or signing",
  "q.business_activity.opt.conference": "Conference or trade event",
  "q.business_activity.opt.exploring":
    "Surveying sites or studying a possible investment",
  "q.business_activity.opt.exploring_meetings":
    "Investment surveys plus business meetings or negotiations",
  "q.business_activity.opt.training": "Giving or receiving training",
  "q.business_activity.opt.other": "Another business activity",
  "why.business_activity":
    "Exploring an investment is assessed as an investment plan, with its own questions. For training or another activity, this tool cannot name a visa; a Bali Zero advisor can help.",
  "q.business_sponsor_confirmed":
    "Has a company sponsor or guarantor confirmed they will support the process?",
  "q.business_sponsor_confirmed.hint":
    "A conversation or possible partner is not a confirmed sponsor.",
  "why.business_sponsor_confirmed":
    "Whether your sponsor has confirmed is recorded as its own yes or no.",

  "q.work_payer":
    "Will an Indonesian-registered company employ and pay you here?",
  "q.work_payer.hint":
    "Not “do you need a work KITAS” — who actually pays you.",
  "why.work_payer":
    "Whether an Indonesian-registered company employs and pays you decides which work or remote-work visas can fit.",
  "q.work_payer.opt.yes": "Yes, an Indonesian entity pays me",
  "q.work_payer.opt.no": "No, I’m paid from abroad",

  "q.work_indonesia_compensation":
    "Will any compensation for this activity come from an Indonesian source?",
  "q.work_indonesia_compensation.hint":
    "Answer about the source of payment, not the currency or bank account.",
  "why.work_indonesia_compensation":
    "Pay from an Indonesian source can exclude some visas, so this answer can change which visas fit. We ask where your pay comes from, not how much.",
  "q.work_sponsor_confirmed":
    "Has an Indonesian work sponsor confirmed they will support the process?",
  "q.work_sponsor_confirmed.hint":
    "A conversation or possible employer is not a confirmed sponsor.",
  "why.work_sponsor_confirmed":
    "Only your yes or no about the sponsor’s confirmation is used here.",

  "q.remote_clients": "Where do your clients or employer sit?",
  "q.remote_clients.hint":
    "This is what separates a remote-worker lane from a work lane.",
  "why.remote_clients":
    "We only use whether you serve Indonesian clients. We do not assume it from where you live.",
  "q.remote_clients.opt.foreign": "Abroad — they pay me from outside Indonesia",
  "q.remote_clients.opt.indonesian":
    "Indonesia — I’m effectively employed here",
  "q.remote_clients.opt.mixed": "A mix of both",

  "q.remote_compensation":
    "Will any remote-work compensation come from an Indonesian source?",
  "q.remote_compensation.hint":
    "This asks where payment originates, not how much you earn.",
  "why.remote_compensation":
    "We only use whether any of your pay comes from an Indonesian source, not how much.",
  "q.remote_employer_country": "In which country is your employer registered?",
  "q.remote_employer_country.hint":
    "Enter one two-letter ISO country code, for example IT.",
  "q.remote_employer_country.label": "Employer country code",
  "why.remote_employer_country":
    "For E33G, your employment agreement must be with a company established outside Indonesia. You can check the company details on your contract.",
  "q.remote_foreign_employment_agreement_confirmed":
    "Do you have an employment agreement with a company established outside Indonesia?",
  "why.remote_foreign_employment_agreement_confirmed":
    "This distinguishes an employment agreement from freelance client work.",
  "q.family_sponsor_golden_visa_confirmed":
    "Does your sponsor hold a Golden Visa?",
  "why.family_sponsor_golden_visa_confirmed":
    "Family eligibility differs for Golden Visa sponsors.",
  "q.remote_annual_income_usd":
    "What is your yearly salary or income, in US dollars?",
  "q.remote_annual_income_usd.hint":
    "Enter the yearly amount in whole US dollars. If you are paid in another currency, enter its US-dollar equivalent.",
  "q.remote_annual_income_usd.label": "Yearly income",
  "why.remote_annual_income_usd":
    "The remote-worker visa (E33G) has a yearly income requirement. The amount is used exactly as you enter it.",
  "q.remote_pt_pma":
    "Is this remote-work plan tied to a committed Indonesian PT PMA?",
  "q.remote_pt_pma.hint":
    "Choose yes only for a real commitment, not a company you may form later.",
  "why.remote_pt_pma":
    "A committed PT PMA can exclude the remote-worker visa, so this answer can change which visas fit. A yes does not mean approval.",

  "q.investment_vehicle": "What is the concrete basis of your plan?",
  "q.investment_vehicle.hint":
    "Your choice decides which route we look at and which questions come next.",
  "q.investment_vehicle.opt.pt_pma": "A committed Indonesian PT PMA",
  "q.investment_vehicle.opt.property": "A qualifying property arrangement",
  "q.investment_vehicle.opt.bank_deposit": "A bank deposit in my own name",
  "q.investment_vehicle.opt.merit": "Merit, talent, or public contribution",
  "q.investment_vehicle.opt.family": "A family-linked route",
  "q.investment_vehicle.opt.capital_market":
    "Capital-market investments only: Indonesian government bonds, shares of companies listed in Indonesia, or mutual funds",
  "q.investment_vehicle.opt.undecided": "I have not chosen a basis yet",
  "why.investment_vehicle":
    "Property or a bank deposit points to the Second Home visa. Your choice decides which route we look at and which questions come next.",
  "q.investment_currency": "Which currency can you commit an amount in?",
  "q.investment_currency.hint":
    "This only decides which amount question comes next. No conversion is ever performed between currencies.",
  "q.investment_currency.opt.idr": "Indonesian rupiah (IDR)",
  "q.investment_currency.opt.usd": "US dollars (USD)",
  "q.investment_currency.opt.still_unsure": "I can't say yet",
  "why.investment_currency":
    "This only chooses which amount question follows. It never chooses a visa path, and no figure is converted between currencies.",
  "q.investment_pt_pma": "Is the PT PMA commitment already concrete?",
  "q.investment_pt_pma.hint":
    "Answer no for an idea, early discussion, or uncommitted plan.",
  "why.investment_pt_pma":
    "Your answer can decide whether the investor visa fits and which questions come next. No amount or status is assumed from it.",
  "q.investment_capital_idr": "What investment capital is committed?",
  "q.investment_capital_idr.hint":
    "Enter the exact whole-rupiah amount you can support with evidence.",
  "q.investment_capital_idr.label": "Committed investment capital",
  "why.investment_capital_idr":
    "The amount is used exactly as you enter it. No threshold is shown or assumed here.",
  "q.investment_amount_usd":
    "What investment amount is committed, in US dollars?",
  "q.investment_amount_usd.hint":
    "Enter the exact whole-dollar amount you can support with evidence.",
  "q.investment_amount_usd.label": "Committed investment amount",
  "why.investment_amount_usd":
    "We record the amount in the currency you chose. No threshold is shown or assumed here, and nothing is converted.",
  "q.investment_paid_up_capital_idr":
    "How much paid-up capital is already documented?",
  "q.investment_paid_up_capital_idr.hint":
    "Enter a whole-rupiah amount; use Not sure rather than estimating.",
  "q.investment_paid_up_capital_idr.label": "Documented paid-up capital",
  "why.investment_paid_up_capital_idr":
    "We use the exact paid-up amount you give, kept separate from your planned investment capital.",
  "q.investment_sponsoring_company_confirmed":
    "Has the Indonesian company in which you personally hold shares confirmed it will sponsor this visa application?",
  "q.family_spouse_application_support_confirmed":
    "Has your Indonesian spouse agreed to provide the visa request letter for your E31A application?",
  "q.family_spouse_application_support_confirmed.opt.yes":
    "Yes, my spouse agreed to provide the letter",
  "q.family_spouse_application_support_confirmed.opt.no":
    "My spouse expressly declined to provide the letter",
  "q.family_spouse_application_support_confirmed.opt.pending":
    "I am waiting for an answer or have not asked yet",
  "why.family_spouse_application_support_confirmed":
    "An E31A application requires a visa request letter from your Indonesian spouse.",
  "q.investment_sponsoring_company_confirmed.opt.yes":
    "Yes, the company confirmed it will sponsor me",
  "q.investment_sponsoring_company_confirmed.opt.no":
    "The company expressly declined to sponsor me",
  "q.investment_sponsoring_company_confirmed.opt.unconfirmed":
    "I am waiting for an answer or have not asked yet",
  "q.investment_sponsoring_company_confirmed.conflict":
    "You selected no sponsor and said the company agreed to sponsor you. Review the sponsor type or change your answer about the company.",
  "q.investment_sponsoring_company_confirmed.edit_sponsor":
    "Change sponsor type",
  "why.investment_sponsoring_company_confirmed":
    "For the E28A investor route, the company in which you hold shares must agree to sponsor your application.",
  "q.investment_own_shareholding_idr":
    "What is the value of your own shares in that Indonesian company, in rupiah?",
  "q.investment_own_shareholding_idr.hint":
    "Enter a whole-rupiah amount for your own shares only, not the whole company's capital.",
  "q.investment_own_shareholding_idr.label": "Value of your own shares",
  "why.investment_own_shareholding_idr":
    "The Investor visa looks at the shares you hold yourself in the sponsoring company, not only at the company's capital.",
  "q.investment_role": "What role would you hold in the company?",
  "q.investment_role.hint": "Choose the exact proposed-role description.",
  "q.investment_role.opt.SHAREHOLDER_DIRECTOR": "Shareholder and director",
  "q.investment_role.opt.SHAREHOLDER_COMMISSIONER":
    "Shareholder and commissioner",
  "q.investment_role.opt.EMPLOYEE": "Employee",
  "q.investment_role.opt.NO_OPERATIONAL_ROLE": "No operational role",
  "q.investment_role.opt.OTHER": "Another role",
  "why.investment_role": "The role you choose is used exactly as selected.",
  "q.investment_establishes_company":
    "Will you establish a company in Indonesia as part of this investment?",
  "q.investment_establishes_company.hint":
    "A branch or subsidiary set up in Indonesia, including one of a company abroad, counts as a company. Answer no if the investment does not involve setting up a company in Indonesia.",
  "why.investment_establishes_company":
    "Only your yes or no about establishing a company is used here.",
  "q.investment_foreign_branch":
    "Are you establishing a branch or a subsidiary of a company that already exists outside Indonesia?",
  "q.investment_foreign_branch.hint":
    "Answer no if the company does not already exist outside Indonesia.",
  "why.investment_foreign_branch":
    "Only your yes or no about a branch or subsidiary of a foreign company is used here.",
  "q.investment_ikn_subsidiary":
    "Will the branch or subsidiary of a company outside Indonesia that you are establishing be located in the new capital, IKN (Ibu Kota Nusantara)?",
  "q.investment_ikn_subsidiary.hint":
    "Answer no for a company located anywhere else in Indonesia.",
  "why.investment_ikn_subsidiary":
    "Only your yes or no about a branch or subsidiary in IKN is used here.",
  "q.investment_capital_market_only":
    "Is your investment only in Indonesian government bonds, shares of companies listed in Indonesia, or mutual funds, without establishing a company?",
  "q.investment_capital_market_only.hint":
    "Answer no if any part of the investment is in anything else.",
  "why.investment_capital_market_only":
    "Only your yes or no about a capital-market-only investment is used here.",
  "q.investment_meets_threshold":
    "Can you meet the minimum amount the official immigration page sets for the visa you are considering?",
  "q.investment_meets_threshold.hint":
    "For a company, branch or subsidiary route the official page asks for a commitment within 90 days of entering Indonesia; for capital-market investments it asks for proof that you already hold them. If you do not know that minimum, answer no: the Oracle never assumes it is met.",
  "why.investment_meets_threshold":
    "Only your yes or no is used here. No amount is shown or assumed here.",
  "q.unit.idr": "IDR",
  "q.unit.usd": "USD",
  "q.unit.usd_month": "USD per month",
  "q.unit.usd_year": "USD per year",

  "q.family_relation": "Who is your sponsor to you?",
  "q.family_relation.hint": "Choose the relationship that can be documented.",
  "q.family_relation.opt.SPOUSE": "My spouse",
  "q.family_relation.opt.CHILD": "My child",
  "q.family_relation.opt.PARENT": "My parent",
  "q.family_relation.opt.SIBLING": "My sibling",
  "q.family_relation.opt.DEPENDENT":
    "Other family member who depends on the sponsor",
  "q.family_relation.opt.STEPCHILD":
    "My step-parent (I am the sponsor's stepchild)",
  "q.family_relation.opt.OTHER": "Another relationship",
  "why.family_relation": "Your relationship is used exactly as selected.",
  "q.marital_status": "What is your current marital status?",
  "q.marital_status.hint": "Choose your current legal status.",
  "q.marital_status.opt.SINGLE": "Single",
  "q.marital_status.opt.MARRIED": "Married",
  "q.marital_status.opt.DIVORCED": "Divorced",
  "q.marital_status.opt.WIDOWED": "Widowed",
  "q.marital_status.opt.OTHER": "Another status",
  "why.marital_status": "Your marital status is used exactly as selected.",
  "q.family_sponsor_nationalities":
    "Which nationalities appear on your sponsor’s passports?",
  "q.family_sponsor_nationalities.hint":
    "Choose each passport country. The answer stays separate from your own nationalities.",
  "q.family_sponsor_nationalities.label": "Sponsor passport countries",
  "why.family_sponsor_nationalities":
    "Your sponsor’s nationality is asked separately and is never copied from your own passports.",
  "q.family_sponsor_status_code":
    "Which stay permit does your sponsor currently hold?",
  "q.family_sponsor_status_code.hint":
    "Choose the option printed on your sponsor’s KITAS/KITAP card — this asks about your sponsor’s permit, not your own status. Choose “I’m not sure” if you cannot confirm it.",
  "why.family_sponsor_status_code":
    "Confirms your sponsor already holds a qualifying stay permit before we name a family visa product for you.",
  "q.family_sponsor_permit_basis":
    "What is the basis of your sponsor's own stay permit?",
  "q.family_sponsor_permit_basis.hint":
    "Choose the closest match to what your sponsor's Indonesian stay permit is for.",
  "q.family_sponsor_permit_basis.opt.EXPERT": "Expert",
  "q.family_sponsor_permit_basis.opt.WORKER": "Sponsored worker",
  "q.family_sponsor_permit_basis.opt.MARITIME_CREW": "Maritime crew",
  "q.family_sponsor_permit_basis.opt.CLERGY": "Religious worker (clergy)",
  "q.family_sponsor_permit_basis.opt.FOREIGN_INVESTMENT": "Foreign investor",
  "q.family_sponsor_permit_basis.opt.SCIENTIFIC_RESEARCH":
    "Scientific researcher",
  "q.family_sponsor_permit_basis.opt.EDUCATION": "Student",
  "q.family_sponsor_permit_basis.opt.FAMILY_REUNIFICATION":
    "Family reunification",
  "q.family_sponsor_permit_basis.opt.REPATRIATION":
    "Repatriation (former Indonesian citizen)",
  "q.family_sponsor_permit_basis.opt.SECOND_HOME": "Second Home visa holder",
  "q.family_sponsor_permit_basis.opt.MEDICAL_TREATMENT": "Medical treatment",
  "q.family_sponsor_permit_basis.opt.WORKING_HOLIDAY": "Working holiday",
  "q.family_sponsor_permit_basis.opt.OTHER": "Another basis",
  "why.family_sponsor_permit_basis":
    "Some permit bases cannot have a family permit added on top of them. This tool cannot check your answer automatically; you can discuss it with a Bali Zero advisor.",
  "q.family_marriage_registered": "Is the marriage officially registered?",
  "q.family_marriage_registered.hint":
    "If your sponsor is your parent, this asks about your parents' marriage. Choose Not applicable if the family relationship involves no marriage.",
  "why.family_marriage_registered":
    "We use your answer as given — yes, no or not sure. We do not assume whether the marriage is registered.",
  "q.family_stepchild_marriage_certificate_confirmed":
    "Can you provide the marriage certificate of your Indonesian parent and their foreign spouse?",
  "q.family_stepchild_marriage_certificate_confirmed.hint":
    "This is the marriage certificate for the mixed Indonesian–foreign marriage the stepchild relationship comes from.",
  "why.family_stepchild_marriage_certificate_confirmed":
    "We ask about this document directly; your answer is recorded as its own yes or no.",
  "q.family_stepchild_birth_certificate_confirmed":
    "Can you provide the stepchild's birth certificate?",
  "q.family_stepchild_birth_certificate_confirmed.hint":
    "The birth certificate should show the biological parent who is part of the mixed marriage.",
  "why.family_stepchild_birth_certificate_confirmed":
    "Birth-certificate evidence is recorded as its own yes or no.",
  "q.family_sponsor_confirmed":
    "Has the family sponsor confirmed they will support the process?",
  "q.family_sponsor_confirmed.general":
    "Has your sponsor agreed to support this application?",
  "q.family_sponsor_confirmed.general.hint":
    "Choose yes only after the sponsor has agreed.",
  "q.family_sponsor_confirmed.hint":
    "Choose yes only after the sponsor has agreed.",
  "why.family_sponsor_confirmed":
    "Your sponsor’s confirmation is recorded as its own yes or no.",
  "q.retirement_penjamin_confirmed":
    "Do you have a penjamin — a licensed visa agency or a person in Indonesia — who will sponsor your retirement KITAS?",
  "q.retirement_penjamin_confirmed.hint":
    "If not, Bali Zero can act as your penjamin.",
  "why.retirement_penjamin_confirmed":
    "The penjamin’s confirmation is recorded as its own yes or no.",

  "q.retirement_basis": "Which basis can you document today?",
  "q.retirement_basis.hint":
    "Pick the basis you can document today. It decides which questions come next.",
  "q.retirement_basis.opt.bank_deposit": "A bank deposit in my own name",
  "q.retirement_basis.opt.property": "A property arrangement",
  "q.retirement_basis.opt.passive_income":
    "Regular monthly income or allowance",
  "q.retirement_basis.opt.family_sponsor": "A penjamin supports my application",
  "q.retirement_basis.opt.undecided": "I have not chosen a basis",
  "why.retirement_basis":
    "Your choice decides which questions come next and which retirement visas can fit your situation.",
  "q.retirement_undecided_basis": "Which of these can you document today?",
  "q.retirement_undecided_basis.hint":
    "Pick whichever basis you can support with evidence. If neither applies, say so — a person is not needed to answer that.",
  "q.retirement_undecided_basis.opt.deposit_or_income":
    "A bank deposit or documented income or allowance",
  "q.retirement_undecided_basis.opt.family_sponsor":
    "A penjamin supports my application",
  "q.retirement_undecided_basis.opt.still_unsure": "I still can't say",
  "why.retirement_undecided_basis":
    "As with the basis question above, this decides which questions come next.",
  "q.secondhome_basis": "Which Second Home basis can you document today?",
  "q.secondhome_basis.hint":
    "Pick the one you can evidence now. Use Not sure rather than guessing.",
  "q.secondhome_basis.opt.bank_deposit": "A bank deposit held in my own name",
  "q.secondhome_basis.opt.property": "A qualifying property",
  "why.secondhome_basis":
    "Your choice decides which evidence questions follow. The basis you do not choose is not counted in your plan; we use the evidence you give.",
  "q.secondhome_deposit_usd": "What bank deposit can you document?",
  "q.secondhome_deposit_usd.hint":
    "Enter the exact whole-dollar amount; use Not sure rather than estimating.",
  "q.secondhome_deposit_usd.label": "Documented bank deposit",
  "why.secondhome_deposit_usd":
    "We use the exact amount you give. No threshold is shown here.",
  "q.secondhome_state_bank":
    "Is the deposit held at an Indonesian state-owned bank?",
  "q.secondhome_state_bank.hint": "Answer from the bank documentation.",
  "why.secondhome_state_bank":
    "Your yes or no is recorded separately from the deposit amount.",
  "q.secondhome_own_name": "Is the full deposit held in your own name?",
  "q.secondhome_own_name.hint": "Do not combine accounts or account holders.",
  "why.secondhome_own_name":
    "Your yes or no is recorded separately. We never assume ownership.",
  "q.secondhome_property_title":
    "What type of Indonesian property title can you document?",
  "q.secondhome_property_title.hint":
    "Under Permenkumham 22/2023, only a completed apartment or flat registered under strata title (hak pakai atas satuan rumah susun) in your own name counts toward the Second Home property route. Villas, leasehold or freehold land, HGB titles, and off-plan units do not.",
  "q.secondhome_property_title.opt.completed_strata":
    "Completed strata-title apartment or flat (hak pakai atas satuan rumah susun)",
  "q.secondhome_property_title.opt.non_qualifying_leasehold_villa_offplan":
    "Villa, leasehold or freehold land, HGB title, or off-plan unit",
  "why.secondhome_property_title":
    "Under Permenkumham 22/2023, only a completed strata-title unit qualifies for the Second Home property route. Selecting another property type records zero qualifying property value and skips the dollar-amount question.",
  "q.secondhome_property_value_usd":
    "What property value can you document for this plan?",
  "q.secondhome_property_value_usd.hint":
    "Enter the exact whole-dollar value supported by documents.",
  "q.secondhome_property_value_usd.label": "Documented property value",
  "why.secondhome_property_value_usd":
    "We record the exact value you give. Ownership and tenure are not assumed.",
  "q.secondhome_passive_income_usd":
    "What monthly income or allowance can you document?",
  "q.secondhome_passive_income_usd.hint":
    "Immigration asks for documentary proof of income or an allowance. Enter the exact whole-dollar monthly amount.",
  "q.secondhome_passive_income_usd.label": "Documented income or allowance",
  "why.secondhome_passive_income_usd":
    "The monthly amount is used as you enter it and is never estimated from your assets.",

  "q.study_level": "What level of study are you planning?",
  "q.study_level.hint": "Choose the level shown by the institution.",
  "q.study_level.opt.PRIMARY": "Primary school",
  "q.study_level.opt.SECONDARY": "Secondary school",
  "q.study_level.opt.VOCATIONAL": "Vocational programme",
  "q.study_level.opt.UNDERGRADUATE": "Undergraduate degree",
  "q.study_level.opt.POSTGRADUATE": "Postgraduate degree",
  "q.study_level.opt.RESEARCH": "Research",
  "q.study_level.opt.OTHER": "Another level",
  "why.study_level": "Your study level is used exactly as selected.",
  "q.study_admission_confirmed":
    "Has an Indonesian institution confirmed your admission?",
  "q.study_admission_confirmed.hint":
    "An application in progress is not confirmed admission.",
  "why.study_admission_confirmed":
    "Admission confirmation is recorded as its own yes or no.",
  "q.study_sponsor_confirmed":
    "Has the institution or study sponsor confirmed support?",
  "q.study_sponsor_confirmed.hint":
    "Choose yes only if the sponsor has agreed.",
  "why.study_sponsor_confirmed":
    "Sponsor confirmation is recorded separately from admission.",

  "q.diaspora_connection": "What is your connection to Indonesia?",
  "q.study_context.unknown": "I don’t know yet",
  "q.study_kek_campus":
    "Is the campus where you will study inside a designated education Special Economic Zone (KEK Pendidikan)?",
  "q.study_kek_campus.hint":
    "Check the address of the campus you will attend. A university can have campuses both inside and outside the zone.",
  "q.study_formal_exchange":
    "Has your host school or university confirmed that you will study on an official student exchange programme?",
  "q.study_formal_exchange.hint":
    "Check your admission or nomination letter. An ordinary degree abroad or a short course does not by itself establish an exchange.",
  "education.review": "Your study programme needs a document check",
  "education.intro":
    "Ask the host institution to verify the details below before choosing a visa for this programme.",
  "education.e30e.title": "E30E · Study in an education Special Economic Zone",
  "education.e30e.unknown":
    "Ask the institution whether your specific campus is in a designated KEK Pendidikan.",
  "education.e30e.documents":
    "Check the campus address, the admission letter and guarantee from the education provider in that zone, and the recommendation from the KEK administrator.",
  "education.e30f.title": "E30F · Official student exchange",
  "education.e30f.unknown":
    "Ask the host whether it has admitted you as an exchange student.",
  "education.e30f.documents":
    "Ask for host admission naming the exchange programme, level and dates. Bring any nomination letter and confirm who provides the guarantee: the host education provider or an Indonesian citizen.",
  "education.classification": "Visa classification decree",
  "education.kek_rule": "Education KEK requirements, article 23",
  "education.study_rule": "Study visa requirements, article 42",
  "q.diaspora_connection.hint":
    "Choose the closest match. Your nationality is asked separately.",
  "q.diaspora_connection.opt.former_wni": "I am a former Indonesian citizen",
  "q.diaspora_connection.opt.descendant":
    "I am a descendant of an Indonesian citizen",
  "q.diaspora_connection.opt.dual":
    "I may hold or have held more than one citizenship",
  "q.diaspora_connection.opt.family": "My connection is through family",
  "q.diaspora_connection.opt.other": "Another connection",
  "why.diaspora_connection":
    "Choosing the multiple-citizenship or ‘another connection’ answer means this tool cannot name a visa; you can discuss your situation with a Bali Zero advisor.",
  "q.diaspora_documents": "Can you document that connection?",
  "q.diaspora_documents.hint":
    "Do not upload documents here; answer only whether evidence exists.",
  "why.diaspora_documents":
    "This answer does not change which visas this tool finds for you.",

  "q.other_purpose": "Which activity is closest to your plan?",
  "q.other_purpose.hint":
    "Choose your planned activity. For humanitarian assistance or volunteering, you can check which documents to prepare.",
  "q.other_purpose.opt.transit": "Transit",
  "q.other_purpose.opt.medical": "Medical treatment or support",
  "q.other_purpose.opt.volunteer": "Humanitarian assistance or volunteering",
  "q.social.unknown": "I don’t know yet",
  "q.social_activity": "What will you actually do with the host in Indonesia?",
  "q.social_activity.opt.aid": "Provide humanitarian assistance",
  "q.social_activity.opt.programme":
    "Take part in an organised volunteer programme",
  "q.social_activity.opt.different": "Another activity",
  "q.social_filing_sponsor":
    "Has a sponsor agreed to submit your visa application through its Indonesian eVisa account?",
  "q.social_filing_sponsor.hint":
    "Answer about the person or organisation that will file the application. An invitation or accommodation alone does not confirm sponsorship.",
  "q.social_activity_letter":
    "Do you have a letter from a government agency or private institution detailing your activities and travel in Indonesia?",
  "q.social_payment_source": "Who would pay you for this activity?",
  "q.social_payment_source.opt.indonesia":
    "A person or company in Indonesia, including if others also pay",
  "q.social_payment_source.opt.overseas": "Only a payer outside Indonesia",
  "social.review.aid": "Humanitarian assistance · C6 document check",
  "social.review.programme": "Volunteer programme · Check the filing index",
  "social.review.aid_detail":
    "The classification includes humanitarian assistance under C6. Have the reviewer check your duties, itinerary and host documents before filing.",
  "social.review.programme_detail":
    "The national C6 guidance covers social visits. Jakarta Pusat Immigration lists C6B for organised volunteer programmes. Ask the filing sponsor to confirm which index Immigration uses for your programme.",
  "social.review.unclear": "Clarify your activity with the host",
  "social.review.unclear_detail":
    "Ask for the name of the programme, your duties and the places you will visit. A reviewer needs these details to identify the appropriate route.",
  "social.review.pay": "Check the work and payment arrangements",
  "social.review.local":
    "You reported payment from a person or company in Indonesia. C6 prohibits local remuneration for your work. Have your duties and payment reviewed for an appropriate work route before starting.",
  "social.review.overseas":
    "You reported payment only from abroad. Give the reviewer your agreement, payer and duties so they can assess the work arrangement before you start.",
  "social.review.unknown_pay":
    "Ask the host whether you will receive wages or another payment, who will pay, and where the payer is based. Have the reviewer check those details before you start.",
  "social.review.sponsor_yes":
    "Bring the sponsor’s confirmation that it will file through its registered eVisa account.",
  "social.review.sponsor_needed":
    "Confirm who will sponsor and file the application through a registered eVisa account. A family connection alone does not establish this commitment.",
  "social.review.letter_yes":
    "Bring the institutional letter for a check of the planned duties and itinerary.",
  "social.review.letter_needed":
    "Request a letter from a government agency or private institution detailing your activities and travel in Indonesia.",
  "social.review.limits":
    "C6 prohibits selling goods or services and receiving remuneration for work from a person or company in Indonesia.",
  "social.source.national": "Immigration · C6 social visits",
  "social.source.decree": "Visa classification · pages 14–15",
  "social.source.programme":
    "Jakarta Pusat Immigration · C6B volunteer programme",
  "q.other_purpose.opt.religious": "Religious activity",
  "q.other_purpose.opt.arts_sport": "Arts or sport",
  "q.other_purpose.opt.journalism": "Journalism or media",
  "q.other_purpose.opt.crew": "Transport crew",
  "q.other_purpose.opt.other": "Something not listed",
  "q.other_purpose.opt.permit_transition":
    "Stay in Indonesia while a new stay permit is processed",
  "q.bridge_destination":
    "Which new stay permit code is on your application receipt?",
  "q.bridge_filing_receipt":
    "Do you have receipts showing you applied and paid for the transitional permit at least three days before your current permit expires?",
  "bridge.documents":
    "Keep your current permit, the new permit application receipt and dated proof of filing and payment for the transitional permit. Immigration issues it from within Indonesia for up to 60 days. It ends if you leave. Ask Immigration to check your dates and status before relying on it.",
  "bridge.source": "Immigration guidance for transitional stay permits",
  "bridge.channel_conflict":
    "You selected an ordinary change of status and then a transitional stay permit. Which procedure is shown on your filing receipt?",
  "outcome.review_named_answer": "Review your answer: {{question}}",
  "outcome.prepare_business_activity":
    "To have the activity assessed, bring the invitation or agenda and explain your duties and who would pay you.",
  "outcome.prepare_investment":
    "Bring the offer or agreement that describes your investment. An advisor can check which route covers that type of investment.",
  "outcome.prepare_diaspora":
    "For a review, describe your connection to Indonesia and bring any records you already have of nationality or family ties.",
  "outcome.prepare_activity":
    "For a review, describe what you will do, where and for whom. Bring any invitation or itinerary you already have.",
  "bridge.check_location":
    "Check the application channel with Immigration. A transitional stay permit is available only from within Indonesia.",
  "bridge.check_origin":
    "Ask Immigration to verify your current permit and its origin. Buying a visitor visa online does not establish that it was a visa on arrival.",
  "bridge.check_expiry":
    "Ask Immigration to check your expiry and receipt dates today. An application or an unpaid receipt alone does not confirm lawful stay.",
  "bridge.check_receipt":
    "Have Immigration check the dated receipts for both the application and the payment before you rely on a transitional stay.",
  "bridge.check_duration":
    "Tell Immigration how long you need to stay. The transitional permit covers up to 60 days and cannot be extended.",
  "bridge.check_destination":
    "Find the new stay permit code on your application receipt so Immigration can verify the destination.",
  "why.other_purpose":
    "Transit can be assessed here. Humanitarian and volunteer activities have a document check. A Bali Zero advisor can review activities that need an individual assessment.",
  "q.other_paid_activity": "Will any part of this activity be paid?",
  "q.other_paid_activity.hint":
    "A paid activity is treated as work, so a yes changes the questions that follow.",
  "why.other_paid_activity":
    "A yes is treated as work and a no as an unpaid activity; either answer decides which visas can fit.",

  "q.stay_days": "How many days do you plan to stay?",
  "q.stay_days.hint":
    "Enter the planned total as a whole number; this is not a legal threshold.",
  "q.stay_days.label": "Planned stay",
  "q.stay_days.unit": "days",
  "why.stay_days":
    "We check your exact planned stay instead of guessing from a broad range.",

  "q.review_gate": "Is there anything else we should know?",
  // Slice A3-M (DRAFT-SPEC-A3-1.v2-M §4.1, M6): the lead no longer promises
  // a human review that no longer happens after A1'/A3-B — see A5's
  // `outcome.disclaimer.complex_to_human` for the same underlying fact.
  "q.review_gate.hint":
    "Tick everything that applies. Every item you tick is reflected in your result; some, such as a criminal record, mean this tool names no visa and a Bali Zero advisor can help.",
  "why.review_gate":
    "Your immigration history can affect your options, and everything you select is noted in your result.",
  "q.review_gate.opt.none": "None of these apply to me",
  "q.review_gate.opt.flagged": "One or more applies",
  // Finding #5 (adversarial review 2026-07-17): "none" is now a first-class
  // checklist item (REVIEW_GATE_ITEMS[0] in tree.ts), mutually exclusive
  // with the real flags below — this is its checklist label.
  "q.review_gate.item.none": "None of these apply to me",
  "q.review_gate.item.criminal_record": "A criminal record, anywhere",
  "q.review_gate.item.health_flag":
    "A health condition immigration may ask about",
  "q.review_gate.item.prior_refusal": "A prior visa refusal or denial",
  "q.review_gate.item.overstay": "A past overstay",
  "q.review_gate.item.blacklist": "A blacklist entry",
  "q.review_gate.item.immigration_investigation":
    "An immigration investigation",
  "q.review_gate.item.pep_or_sanctions":
    "A politically exposed person or sanctions concern",
  "q.review_gate.item.source_of_funds_unclear":
    "Unclear or incomplete source-of-funds evidence",
  "q.review_gate.item.diplomatic_passport": "A diplomatic passport",
  "q.review_gate.item.ambiguous_sponsor":
    "The proposed sponsor is not yet clear",
  "q.review_gate.item.activity_boundary":
    "The planned activity may cross more than one category",
  "q.review_gate.item.not_certain": "I’m not certain about any of the above",
  "q.review_gate.none_selected": "None of these apply to me",

  "notsure.trigger": "Not sure?",
  "assumption.in_indonesia":
    "You weren’t sure where you are, so we recorded that as unresolved instead of assuming it. You can discuss it with a Bali Zero advisor.",
  "assumption.permit_expiry":
    "You weren’t sure when your current stay permission expires, so no deadline was inferred.",
  "assumption.stay_days":
    "You weren’t sure about the planned stay, so no duration was inferred.",
  "assumption.work_payer":
    "You weren’t sure who pays you, so this remains unresolved. You can discuss it with a Bali Zero advisor.",
  "assumption.remote_clients":
    "You weren’t sure where your clients are based, so this remains unresolved. You can discuss it with a Bali Zero advisor.",
  "assumption.secondhome_deposit_usd":
    "For this assessment, a bank-deposit amount you cannot confirm counts as zero. You can discuss it with a Bali Zero advisor.",
  "assumption.secondhome_property_title":
    "If you are unsure whether the property has a completed strata title in your own name, this assessment counts the qualifying property value as zero. You can discuss it with a Bali Zero advisor.",
  "assumption.secondhome_property_value_usd":
    "For this assessment, a property value you cannot confirm counts as zero. You can discuss it with a Bali Zero advisor.",
  "assumption.secondhome_passive_income_usd":
    "For this assessment, monthly income or allowance you cannot confirm counts as zero. You can discuss it with a Bali Zero advisor.",
  "assumption.secondhome_state_bank":
    "If you are unsure whether the deposit is at an Indonesian state-owned bank, this assessment treats that answer as “no”. You can discuss it with a Bali Zero advisor.",
  "assumption.secondhome_own_name":
    "If you are unsure whether the entire deposit is in your own name, this assessment treats that answer as “no”. You can discuss it with a Bali Zero advisor.",
  "assumption.study_admission_confirmed":
    "If you are unsure whether your admission is confirmed, this assessment treats that answer as “no”. You can discuss it with a Bali Zero advisor.",
  "assumption.study_sponsor_confirmed":
    "If you are unsure whether your study sponsor has confirmed support, this assessment treats that answer as “no”. You can discuss it with a Bali Zero advisor.",
  "assumption.diaspora_documents":
    "If you are unsure whether you can document the connection, your answer is treated as “no”. You can discuss it with a Bali Zero advisor.",
  "assumption.retirement_basis":
    "If you are unsure which basis you can document, the basis is treated as undecided. You can discuss it with a Bali Zero advisor.",
  "assumption.retirement_penjamin_confirmed":
    "If you are unsure whether you have a penjamin, this assessment treats that answer as “no”; Bali Zero can act as your penjamin.",
  "assumption.generic":
    "You marked “Not sure” for “{{question}}”; no value was inferred.",

  "whyweask.trigger": "Why we ask",
  "whyweask.trigger.aria": "Why we ask this question",

  "back.button": "Back",
  "question.continue": "Continue",
  "question.invalid_country_codes":
    "Choose a country from the verified list, or select Not listed.",
  "question.country_picker.placeholder": "Choose a country",
  "question.country_picker.search": "Search countries",
  "question.country_picker.search_placeholder": "Type a country name…",
  "question.country_picker.not_listed": "Other / not listed",
  "question.country_picker.add": "Add country",
  "question.country_picker.selected": "Selected countries",
  "question.country_picker.remove": "Remove {{country}}",
  "question.country_picker.max":
    "You can add up to {{count}} passport countries. Remove one to choose another.",
  "question.whole_digits":
    "Enter a whole number. Use digits only, without spaces, commas or decimal points.",
  "question.number_range": "Enter a whole number from {{min}} to {{max}}.",
  "question.single_line":
    "The text contains a line break. Replace the whole number by typing or pasting only the digits.",
  "question.invalid_status_code":
    "Enter the exact permit code shown on the document, using letters and numbers only.",
  "restart.button": "Start over",
  "verdict.edit_answers": "Edit answers",

  "tree.edit_aria": "Edit answer: {{question}}",
  "tree.breadcrumb_label": "Current interview branch",
  "tree.framing": "Start",
  "tree.in_indonesia": "Where you are",
  "tree.permit_expiry": "Permit window",
  "tree.holds_stay_permit": "Stay permit",
  "tree.current_status_code": "Current status",
  "tree.stay_permit_code": "Permit code",
  "tree.renewal_paid": "Renewal payment",
  "tree.overstay_days": "Active overstay",
  "tree.wants_onshore_conversion": "Conversion intent",
  "tree.application_channel": "Application channel",
  "tree.nationalities": "Passports",
  "tree.birth_date": "Age check",
  "tree.category": "Category",
  "tree.trip_scope": "Trip purpose",
  "tree.entry_pattern": "Entry pattern",
  "tree.sponsor_category": "Sponsor category",
  "tree.business_activity": "Business activity",
  "tree.business_sponsor_confirmed": "Company sponsor",
  "tree.work_payer": "Who pays you",
  "tree.work_indonesia_compensation": "Payment source",
  "tree.work_sponsor_confirmed": "Work sponsor",
  "tree.sponsor_government_invitation": "Government invitation",
  "tree.sponsor_government_collaboration": "Government collaboration",
  "tree.sponsor_world_figure_invitation": "World-figure invitation",
  "tree.sponsor_diplomatic_household": "Diplomatic household",
  "tree.sponsor_trade_office": "Trade office sponsor",
  "tree.remote_clients": "Where clients sit",
  "tree.remote_compensation": "Payment source",
  "tree.remote_employer_country": "Employer country",
  "tree.remote_pt_pma": "PT PMA link",
  "tree.stay_days": "Length of stay",
  "tree.investment_vehicle": "Investment basis",
  "tree.investment_pt_pma": "PT PMA commitment",
  "tree.investment_capital_idr": "Investment capital",
  "tree.investment_paid_up_capital_idr": "Paid-up capital",
  "tree.investment_role": "Company role",
  "tree.investment_establishes_company": "Company in Indonesia",
  "tree.investment_foreign_branch": "Foreign branch or subsidiary",
  "tree.investment_ikn_subsidiary": "Branch or subsidiary in IKN",
  "tree.investment_capital_market_only": "Capital market only",
  "tree.investment_meets_threshold": "Published minimum",
  "tree.family_relation": "Family relationship",
  "tree.marital_status": "Marital status",
  "tree.family_sponsor_nationalities": "Sponsor passports",
  "tree.family_sponsor_status_code": "Sponsor status",
  "tree.family_sponsor_permit_basis": "Sponsor permit basis",
  "tree.family_marriage_registered": "Marriage record",
  "tree.family_stepchild_marriage_certificate_confirmed":
    "Parents' marriage certificate",
  "tree.family_stepchild_birth_certificate_confirmed": "Birth certificate",
  "tree.family_sponsor_confirmed": "Family sponsor",
  "tree.retirement_penjamin_confirmed": "Retirement penjamin",
  "tree.retirement_basis": "Long-stay basis",
  "tree.secondhome_basis": "Second Home basis",
  "tree.secondhome_deposit_usd": "Bank deposit",
  "tree.secondhome_state_bank": "Bank type",
  "tree.secondhome_own_name": "Account holder",
  "tree.secondhome_property_value_usd": "Property value",
  "tree.secondhome_passive_income_usd": "Income or allowance",
  "tree.study_level": "Study level",
  "tree.study_admission_confirmed": "Admission",
  "tree.study_sponsor_confirmed": "Study sponsor",
  "tree.diaspora_connection": "Diaspora context",
  "tree.diaspora_documents": "Connection evidence",
  "tree.other_purpose": "Activity context",
  "tree.other_paid_activity": "Paid activity",
  "tree.review_gate": "Safety check",
  "tree.confirmation": "Your answers",
  "tree.verdict": "Verdict",
  "tree.sr_path_label": "Your path so far",
  "tree.sr_status.done": "answered",
  "tree.sr_status.current": "current step",
  "tree.sr_status.pending": "not yet reached",
  "tree.sr_status.pruned": "different interview branch",

  "paths.counter.label": "{{count}} interview {{plural:branch|branches}}",
  "paths.counter.aria":
    "{{count}} interview {{plural:branch|branches}} remaining",

  "confirmation.title": "Here’s what you told us",
  "confirmation.your_answers": "Your answers",
  "confirmation.group.location": "Current situation",
  "confirmation.group.identity": "About you",
  "confirmation.group.intent": "Your intent",
  "confirmation.group.details": "Your plan details",
  "confirmation.group.review": "Review signals",
  "confirmation.assumptions_title": "Assumptions we made",
  "confirmation.edit": "Edit",
  "confirmation.paths_remaining":
    "{{count}} interview {{plural:branch|branches}} remaining",
  "confirmation.price_preview":
    "If a supported Bali Zero service has verified pricing, it will appear as one all-inclusive amount.",
  "confirmation.cta": "See my options",

  // ENDING-ROUND E1: friendly ending surface, same canonical meaning — the
  // engineering-wall copy ("Supported paths found" / "The deterministic
  // engine supports…") moved to `outcome.why_fits`/`outcome.why_supported`
  // where it still belongs; the hero headline now reads as a person talking.
  "verdict.headline.SUPPORTED_CANDIDATES": "A path forward.",
  "verdict.headline.HUMAN_REVIEW_REQUIRED": "Some details need a closer look",
  "verdict.headline.NO_SUPPORTED_PATH":
    "This exact path isn’t supported — here’s what instead",
  // A NO_SUPPORTED_PATH with ZERO alternatives must not promise "what instead"
  // or an open door: not an `OutcomeState`, an override selected by
  // `VerdictReveal`/`buildShareSummary` exactly like SECOND_HOME_STUDIO.
  "verdict.headline.NO_SUPPORTED_PATH_NO_DOOR":
    "This path isn’t one this tool can confirm",
  // ENDING-ROUND E2: truthful in-page language — the previous "saved"
  // wording overclaimed persistence; only the current page still holds the
  // answers.
  "verdict.headline.TEMPORARILY_UNAVAILABLE": "A pause in the journey.",
  "verdict.headline.NEEDS_INPUT": "A little more to go",
  // D23 "OPTION B-STUDIO": not a real `OutcomeState` — an override VerdictReveal
  // selects instead of `verdict.headline.HUMAN_REVIEW_REQUIRED` when the
  // Studio code is the ONLY review reason. Must never say a person/consultant
  // reviews or checks anything, and must never state a figure the visitor
  // did not declare — the specific numbers already live in the reason's own
  // copy (`SECOND_HOME_BELOW_THRESHOLD_STUDIO`), rendered lower on the page.
  "verdict.headline.SECOND_HOME_STUDIO":
    "Below the Second Home guarantee threshold",
  "verdict.evaluating": "Checking your options…",
  "verdict.eligibility.eligible": "Eligible",
  "verdict.eligibility.likely": "Likely",
  "verdict.eligibility.conditional": "Conditional",
  "verdict.eligibility.likely-not": "Likely not",
  "verdict.state_description.SUPPORTED_CANDIDATES":
    "These options match the answers you gave.",
  "verdict.state_description.HUMAN_REVIEW_REQUIRED":
    "See what needs checking below. You can ask a Bali Zero advisor for help.",
  "verdict.state_description.NO_SUPPORTED_PATH":
    "We won’t force a fit that isn’t there — here is what your answers do open.",
  "verdict.state_description.NO_SUPPORTED_PATH_NO_DOOR":
    "The details below explain what prevented a match. Use them to check your answers or prepare for a review.",
  "verdict.state_description.TEMPORARILY_UNAVAILABLE":
    "We can’t check your options right now. Your answers are still on this page.",
  "verdict.state_description.NEEDS_INPUT":
    "Finish the interview to see your options.",
  // Must not repeat the Studio sentence that closes the reason's own copy,
  // which renders directly under this description.
  "verdict.state_description.SECOND_HOME_STUDIO":
    "The guarantee figure you declared doesn’t reach the Second Home (E33) thresholds yet. Why, and where to check the other routes, is right below.",
  "verdict.provenance_headline.CLIENT_GUARD": "We can’t verify a result yet",
  "verdict.provenance_headline.NETWORK_FAILURE":
    "We couldn’t reach the decision service",
  "verdict.provenance_headline.SHADOW": "Assessment verification in progress",
  "verdict.provenance_headline.PREVIEW": "Preview only — not a live decision",
  "verdict.provenance_description.CLIENT_GUARD":
    "Check the details below. You can review your answers or ask an advisor for help.",
  "verdict.provenance_description.NETWORK_FAILURE":
    "No result was generated. Your answers were not replaced with a guess.",
  "verdict.provenance_description.SHADOW":
    "Your assessment was recorded for verification; no visa path is shown in this mode.",
  "verdict.provenance_description.PREVIEW":
    "This screen is test data for product review and cannot support a recommendation.",

  "outcome.timeline_title": "Timeline",
  "outcome.timeline_pending":
    "Bali Zero has no confirmed processing time for this visa yet. A Bali Zero advisor can help you check the latest estimate before you book travel.",
  "outcome.path_counter": "Path {{index}} of {{total}}",
  "outcome.jump_to": "Go to {{code}}",
  "outcome.back_to_paths": "Back to visa options",
  "outcome.b1_method": "How will you apply for B1?",
  "outcome.b1_online": "Online",
  "outcome.b1_arrival": "On arrival",
  "outcome.visit_length": "You chose a {{days}}-day stay.",
  "outcome.short_comparison":
    "Your nationality allows B1 on arrival for 30 days, extendable once. C1 covers up to 60 days without an extension. Apply for C1 online before travel with a three-month bank statement showing at least USD 2,000 or equivalent.",
  "outcome.checked": "{{code}} documents checked: {{done}} of {{total}}",
  "outcome.checked_on": "Checked on {{date}} against the sources above.",
  "outcome.checked_on_plain": "Checked on {{date}}.",
  "outcome.price_label": "All-inclusive price",
  "outcome.visa_application_price": "Visa application price",
  "outcome.price_all_inclusive":
    "Government fees and Bali Zero service included.",
  "outcome.duration_years": "{{count}}-year stay permit",
  "outcome.duration_days": "{{count}}-day stay permit",
  "outcome.duration_quote": "Quote needed for {{label}}",
  "outcome.duration_alternative": "Also available: {{label}} — {{price}}",
  "outcome.duration_extension":
    "Your planned stay is longer than the longest permit here — ask your advisor about renewal before it expires.",
  "outcome.stay_permit_renewal.365_5":
    "This permit is renewable 1 year at a time, up to 5 times.",
  "outcome.stay_permit_renewal.d12":
    "Each entry allows up to 180 days. If Immigration approves one extension of up to 180 more days, you can stay up to 360 consecutive days. For this extension, a sponsor can apply online through their registered eVisa account. The visa’s one- or two-year validity is separate from your stay allowance. This visit permit cannot be converted into a limited stay permit (ITAS).",
  "outcome.stay_permit_renewal.60_2":
    "This stay can be extended up to 2 times, 60 days each, for up to 180 days in total.",
  "outcome.stay_permit_renewal.per_entry_60_2":
    "Each entry allows a 60-day stay, extendable up to 2 times by 60 days.",
  "outcome.stay_permit_longer_stay.verified":
    "For a longer stay, you can request an extension. Immigration decides whether to approve it.",
  "outcome.stay_permit_longer_stay.unknown":
    "Your plan exceeds the initial stay. Check your options before you travel.",
  "outcome.duration_label_years": "{{count}} {{plural:year|years}}",
  "outcome.duration_label_days": "{{count}} days",
  "outcome.price_valid_until": "Quote valid until {{date}}",
  // Finding #17 (adversarial review 2026-07-17): "Free"/WhatsApp summary
  // header were hardcoded English/Indonesian ternaries in OutcomeSheet.tsx
  // instead of dict entries — invisible to the i18n parity test and to
  // anyone editing copy without reading the component source.
  "outcome.price_free": "Free",
  "outcome.whatsapp_summary_header": "Visa Oracle decision summary:",
  "outcome.c12_extension_title": "Extending your C12 stay",
  "outcome.c12_extension_180":
    "If your initial permit grants 180 days, your sponsor can apply for a further 180 days. Immigration must approve the extension. Your total stay is limited to 12 months from arrival.",
  "outcome.c12_extension_60":
    "For a 60-day initial permit, confirm the available extension period with Immigration before planning a longer stay.",
  "outcome.c12_extension_source": "See Palembang Immigration’s extension table",
  "outcome.checklist_title": "Documents you’ll want ready",
  "outcome.prohibited_title": "What this permit does not allow",
  "outcome.next_steps_title": "What to do next",
  "d12_visit.title": "Considering a pre-investment visit?",
  "d12_visit.scope":
    "General information for a separate pre-investment visit. D12 is for surveys or feasibility studies. Each entry allows up to 180 days. If Immigration approves one extension of up to 180 days, the stay can reach 360 days. D12 does not authorize employment and cannot be converted directly to a limited stay permit (ITAS).",
  "d12_visit.over_max":
    "A single D12 stay cannot cover your full requested duration. This is not an eligible D12 route for a stay above 360 continuous days.",
  "d12_visit.link": "Check the D12 requirements with Indonesian Immigration",
  "d12_visit.reassess": "Reassess my trip as a business visit",
  "outcome.whatsapp_cta": "Continue on WhatsApp",
  "outcome.qr_aria":
    "QR code — scan to continue this summary on WhatsApp on your phone",
  "outcome.print_cta": "Print / save as PDF",
  "outcome.copy_cta": "Copy summary",
  "outcome.copy_confirmed": "Copied to clipboard",
  "outcome.copy_failed": "Couldn't copy — try selecting the text manually",
  "outcome.share_title": "Visa Oracle decision summary",
  "outcome.share_cta": "Share summary",
  "outcome.share_confirmed": "Shared",
  "outcome.decision_reference": "Decision reference: {{id}}",
  "outcome.supported_paths": "Supported paths",
  "outcome.b1_c1_comparison":
    "Your nationality makes B1 available on arrival for 30 days, extendable once. Your visit{{duration}} also fits C1, which allows up to 60 days initially and up to 180 days with extensions. Apply for C1 online before travel with a three-month bank statement showing at least USD 2,000 or the equivalent.",
  "outcome.visit_duration": " ({{days}} days)",
  "outcome.rank": "Rank {{rank}}",
  "outcome.axis.legal": "Legal eligibility",
  "outcome.axis.operational": "Current availability",
  "outcome.axis.service": "Bali Zero service",
  "outcome.status.SUPPORTED": "Supported",
  "outcome.status.CONDITIONAL": "Conditional",
  "outcome.status.NOT_SUPPORTED": "Not supported",
  "outcome.status.UNKNOWN": "Unknown",
  "outcome.status.AVAILABLE": "Available",
  "outcome.status.TEMPORARILY_UNAVAILABLE": "Temporarily unavailable",
  "outcome.status.CONTACT_REQUIRED": "Contact required",
  "outcome.status.NOT_OFFERED": "Not offered",
  "outcome.why_supported": "Why this path is supported",
  "outcome.timeline_none":
    "Nothing to process in advance — entry is granted at the border.",
  "outcome.timeline_within_one": "Typically within 1 working day",
  "outcome.timeline_typical_exact": "Typically {{days}} working days",
  "outcome.timeline_typical_range": "Typically {{min}}–{{max}} working days",
  "outcome.share_timing_indicative": "{{typical}} (indicative)",
  "outcome.timeline_if_today":
    "If your documents are complete today: around {{from}} – {{to}}.",
  "outcome.timeline_if_today_single":
    "If your documents are complete today: around {{date}}.",
  "outcome.timeline_indicative":
    "Indicative Bali Zero timing in Indonesian working days, counted from when your documents are complete. Ditjen Imigrasi sets the actual timeline. Check the latest estimate before booking travel.",
  "outcome.document_status.CONDITIONAL": "Conditional",
  "outcome.document_status.UNKNOWN": "To be confirmed",
  // ENDING-ROUND E3: "abstained" is engine jargon.
  "verdict.headline.LOCAL_PAY": "Let’s check your employment options",
  "verdict.state_description.LOCAL_PAY":
    "You said an Indonesian person or company would pay you for your work. To assess that work, we need a few details about your employment.",
  "outcome.needs_input_body": "A few details are still missing:",
  "outcome.next_detail": "Let’s check one detail first.",
  "outcome.answer_missing_input": "Answer this",
  "outcome.retryable": "You can safely try this evaluation again.",
  "outcome.not_retryable":
    "Check the details below before continuing. You can ask a Bali Zero advisor for help.",
  "outcome.sources_title": "Sources used for this decision",
  "outcome.source_page": "Visa page",
  "outcome.source_catalog": "Visa catalogue entry",
  "outcome.source_context": "Related reference",
  "outcome.source_unavailable":
    "Page unavailable when checked on 29 December 2026.",
  "outcome.source_show_dates": "Show source dates",
  "outcome.source_hide_dates": "Hide source dates",
  "outcome.source_dates":
    "Source record from {{effective}} · last checked {{observed}} (UTC)",
  "outcome.source_archive_dates":
    "Source record from {{effective}} · Record checked on {{observed}} (UTC)",
  "outcome.source_record.CURRENT": "Original record",
  "outcome.source_record.UNKNOWN": "Original record freshness unknown",
  "outcome.source_record.STALE": "Check the original record again.",
  "outcome.source_register": "BPK · {{document}} · effective {{from}}",
  "outcome.freshness.CURRENT": "Current",
  "outcome.freshness.STALE": "This source needs to be checked again.",
  "outcome.freshness.UNKNOWN": "Check status unknown",
  "outcome.provenance.CLIENT_GUARD.title": "Further checks are needed",
  "outcome.provenance.CLIENT_GUARD.body":
    "We can’t show a visa option until these details are verified.",
  "outcome.provenance.NETWORK_FAILURE.title": "Decision service unavailable",
  "outcome.provenance.NETWORK_FAILURE.body":
    "We couldn’t reach the decision service. Nothing was guessed — please try again in a few minutes.",
  "outcome.provenance.SHADOW.title": "Verification mode",
  "outcome.provenance.SHADOW.body":
    "This assessment was recorded for verification; no visa path is shown in this mode.",
  "outcome.provenance.PREVIEW.title": "Preview data",
  "outcome.provenance.PREVIEW.body":
    "This content exists only for testing and is not a recommendation.",
  // ENDING-ROUND E8: "Assumptions & caveats, dated" read as a provenance
  // stamp; the dates themselves move to `.oracle-print-only`.
  "outcome.assumptions_receipt_title": "What we assumed",
  "outcome.assumptions_receipt_empty":
    "No assumptions were needed — every answer was given directly.",
  "outcome.freshness_stamp": "Checked against the rules on {{date}}",
  "outcome.disclaimer.not_government":
    "This is a private decision-support tool, not a government service.",
  "outcome.disclaimer.based_on_facts":
    "The result reflects only the facts you entered and the dated sources shown above.",
  "outcome.disclaimer.not_approval":
    "It is not an approval, a guarantee, or a filing.",
  "outcome.disclaimer.complex_to_human":
    "If you disclosed a criminal record or gave an answer these rules cannot assess, seek advice before relying on a visa option. Other disclosures appear as conditions to check before you apply. Ditjen Imigrasi makes the final decision.",
  // D23 "OPTION B-STUDIO": replaces `outcome.disclaimer.complex_to_human` on
  // a Studio-only hold, which is never a human/consultant hold.
  "outcome.disclaimer.second_home_studio":
    "This result is about a declared guarantee figure below the Second Home (E33) thresholds — the Second Home Studio shows the routes and the numbers for your case.",
  "outcome.alternatives_title": "The door that is open",
  "outcome.alternatives_intro": "Another route this tool can confirm for you.",
  "outcome.no_path_body":
    "The combination you described does not match any visa path this tool can confirm.",
  "outcome.temporarily_unavailable_body":
    "We can’t run the check right now. Please try again in a few minutes.",
  "outcome.human_review_body":
    "Some details need further review. You can discuss them with a Bali Zero advisor.",
  // Slice A2 (PLAN VISA-ORACLE-DW-20260919 §1.6): `notices[]` rendered next
  // to whatever verdict is already shown, on every state that can carry one.
  // ENDING-ROUND E9: no test pins the old title text (verified 2026-09-27).
  "outcome.conditions.title": "Before you apply",
  // S1 (GATE-A2-REPORT-6849 MEDIUM-2): the prior wording ("do not change
  // the result above") read as a reassurance that the disclosed matter has
  // no bearing on the outcome — false for a PEP/sanctions or source-of-funds
  // condition, whose submission-time check absolutely can change it. State
  // the engine fact only: a condition attached, checked with the visitor.
  "outcome.conditions.intro":
    "Check these points before submitting an application. A Bali Zero advisor can help.",
  "outcome.review_group_case.title": "What to discuss with a Bali Zero advisor",
  "outcome.review_group_system.title":
    "Checks on our side, not on your answers",
  "outcome.review.element.rule": "Why this is paused",
  "outcome.review.element.checked": "What the reviewer checks",
  "outcome.review.element.prepare": "What to prepare",
  "outcome.review.element.handling": "How this is handled",
  "outcome.review_cause_unsure": "You answered “Not sure” to: {{question}}",
  "outcome.review_cause_answer": "You answered “{{answer}}” to: {{question}}",
  "outcome.review_cause_edit_aria": "Edit your answer to: {{question}}",
  "outcome.overstay_reassurance":
    "Overstay is fixable. It is not the end of your story here.",
  // D23 "OPTION B-STUDIO" (2026-09-16): this ONE review code is never
  // introduced with "needs a person's judgment" (`outcome.human_review_
  // body`) — it routes to a self-serve calculator, not a person.
  "outcome.second_home_studio_link": "Open the Second Home Studio",

  "prototype.badge": "Visa decision support",
  "prototype.badge.detail":
    "Only paths this tool can confirm appear as supported.",

  "theme.toggle.aria": "Switch between light and dark",
  "theme.toggle.light": "Light",
  "theme.toggle.dark": "Dark",
  "language.toggle.aria": "Switch language",
  "language.option.en": "EN",
  "language.option.id": "ID",
  "language.option.en.aria": "EN, switch to English",
  "language.option.id.aria": "ID, switch to Bahasa Indonesia",

  "footer.disclaimer":
    "Visa Oracle is private decision support. It is not a government service, approval, or filing — Ditjen Imigrasi decides. Viewing this result doesn’t request a consultation.",
  "footer.privacy": "Visa Oracle privacy policy",
  "tree.investment_currency": "Investment currency",
  "tree.investment_amount_usd": "Investment amount",
  "tree.retirement_undecided_basis": "Long-stay route",

  // ENDING-ROUND additive keys (E4/E5/E7): presentation-only friendly
  // ending copy, same canonical meaning as the jargon they replace.
  "outcome.why_fits": "Why this fits",
  "outcome.reason_generic":
    "The assessment supports this option for the answers you provided.",
  "outcome.legal_references": "Legal references",
  // E5 extension: found via a live NO_SUPPORTED_PATH screenshot showing
  // "Verified reason: NO_SUPPORTED_PATH" — `noPathReasons` shares the same
  // raw-code fallback as a candidate's support reasons, but "the assessment
  // supports this option" would be false inside a NOT-supported result.
  "outcome.reason_generic_no_path":
    "This path isn't supported for the answers you provided.",
} as const;

type Keys = keyof typeof en;

const id: Record<Keys, string> = {
  "framing.title": "Peta, bukan permohonan",
  "framing.body":
    "Jawab dengan jujur, termasuk “Saya tidak tahu.” Tidak ada yang diajukan di sini; jawaban Anda menentukan pertanyaan berikutnya dan visa mana yang sesuai.",
  "framing.cta": "Mulai",

  "q.in_indonesia": "Apakah Anda sedang berada di Indonesia sekarang?",
  "q.in_indonesia.hint":
    "Ini menentukan pertanyaan mana yang relevan selanjutnya.",
  "q.in_indonesia.opt.yes": "Ya, saya di sini",
  "q.in_indonesia.opt.no": "Belum, saya sedang merencanakan",
  "why.in_indonesia":
    "Lokasi Anda saat ini menentukan pertanyaan berikutnya dan pilihan mana yang dapat berlaku bagi Anda.",

  "q.permit_expiry": "Kapan izin tinggal Anda saat ini berakhir?",
  "q.permit_expiry.hint":
    "Tanggal pada visa atau ITAS/KITAS Anda — bukan paspor.",
  "q.permit_expiry.label": "Tanggal berakhir",
  "why.permit_expiry":
    "Kami memerlukan tanggal yang sebenarnya untuk melihat sisa waktu Anda. Tanggal ini dapat mengubah pertanyaan berikutnya.",
  "q.current_status_code":
    "Kode apa yang tercantum pada izin tinggal Anda saat ini?",
  "q.current_status_code.hint":
    "Masukkan kode yang tercetak persis. Pilih Tidak yakin daripada menerjemahkan nama izin.",
  "q.current_status_code.label": "Kode izin saat ini",
  "q.current_status_code.opt.A1": "A1",
  "q.current_status_code.opt.B1":
    "B1 — visa kunjungan saat kedatangan untuk wisata (VOA atau e-VOA)",
  "q.current_status_code.opt.C1": "C1",
  "q.current_status_code.opt.C2": "C2",
  "q.current_status_code.opt.C6": "C6",
  "q.current_status_code.opt.ITK_FROM_BVK":
    "Izin Tinggal Kunjungan (ITK) dari Bebas Visa Kunjungan (BVK)",
  "q.current_status_code.opt.ITK_FROM_VISIT_C":
    "Izin Tinggal Kunjungan (ITK) dari visa C",
  "q.current_status_code.opt.ITK_FROM_VISIT_D":
    "Izin Tinggal Kunjungan (ITK) dari visa D",
  "q.current_status_code.opt.ITK_PERALIHAN": "ITK Peralihan",
  "q.current_status_code.opt.other":
    "Kode lain — tanyakan kepada konsultan Bali Zero",
  "why.current_status_code":
    "Kami memakai kode persis seperti yang tercetak pada izin Anda. Kode ini tidak pernah ditebak dari nama izin.",
  "q.holds_stay_permit":
    "Apakah Anda saat ini memegang izin tinggal terbatas atau tetap (KITAS / KITAP)?",
  "why.holds_stay_permit":
    "Jawaban Anda menentukan pertanyaan berikutnya tentang izin tinggal Anda saat ini.",
  "q.stay_permit_code": "Kode apa yang tercantum pada izin Anda?",
  "q.stay_permit_code.hint":
    "Masukkan kode persis dari kartu Anda. Pilih Tidak yakin daripada menebak.",
  "q.stay_permit_code.opt.E23": "E23 — Visa Kerja",
  "q.stay_permit_code.opt.E23U":
    "E23U — Visa Kerja Asisten Rumah Tangga Diplomat Asing",
  "q.stay_permit_code.opt.E23V": "E23V — Visa Kerja Kantor Dagang dan Ekonomi",
  "q.stay_permit_code.opt.E28A": "E28A — Visa Investor",
  "q.stay_permit_code.opt.E28B": "E28B — Visa Investor Pendirian Perusahaan",
  "q.stay_permit_code.opt.E28C": "E28C — Visa Investor Pasar Modal",
  "q.stay_permit_code.opt.E28D":
    "E28D — Visa Investor Pendirian Cabang atau Anak Perusahaan",
  "q.stay_permit_code.opt.E28F":
    "E28F — Visa Investor Pendirian Cabang atau Anak Perusahaan di Ibu Kota Nusantara",
  "q.stay_permit_code.opt.E30": "E30 — Visa Pendidikan",
  "q.stay_permit_code.opt.E30A": "E30A — Visa Pendidikan Dasar dan Menengah",
  "q.stay_permit_code.opt.E30B": "E30B — Visa Pendidikan Tinggi",
  "q.stay_permit_code.opt.E30E":
    "E30E — Visa Pendidikan Kawasan Ekonomi Khusus",
  "q.stay_permit_code.opt.E30F": "E30F — Visa Pertukaran Pelajar",
  "q.stay_permit_code.opt.E31A": "E31A — Visa Keluarga Suami/Istri WNI",
  "q.stay_permit_code.opt.E31B":
    "E31B — Visa Keluarga Suami/Istri Pemegang ITAS/ITAP",
  "q.stay_permit_code.opt.E31C":
    "E31C — Visa Keluarga Anak Hasil Perkawinan Sah WNA-WNI",
  "q.stay_permit_code.opt.E31D":
    "E31D — Visa Keluarga Anak Bawaan WNA Perkawinan Sah WNA-WNI",
  "q.stay_permit_code.opt.E31E": "E31E — Visa Keluarga Anak Pemegang ITAS/ITAP",
  "q.stay_permit_code.opt.E31F":
    "E31F — Visa Keluarga Anak dengan Orang Tua WNI",
  "q.stay_permit_code.opt.E31G": "E31G — Visa Keluarga Orang Tua dari Anak WNI",
  "q.stay_permit_code.opt.E31H":
    "E31H — Visa Keluarga Orang Tua dari Anak Pemegang ITAS/ITAP",
  "q.stay_permit_code.opt.E31J":
    "E31J — Visa Keluarga Anak yang Bergabung dengan Saudara Kandung Pemegang ITAS/ITAP",
  "q.stay_permit_code.opt.E33": "E33 — Visa Rumah Kedua",
  "q.stay_permit_code.opt.E33A":
    "E33A — Visa Rumah Kedua Tenaga Ahli Undangan Pemerintah",
  "q.stay_permit_code.opt.E33B":
    "E33B — Visa Rumah Kedua Kolaborasi Keahlian Khusus",
  "q.stay_permit_code.opt.E33C":
    "E33C — Visa Rumah Kedua Tokoh Dunia Undangan Pemerintah",
  "q.stay_permit_code.opt.E33E":
    "E33E — Visa Rumah Kedua Lansia untuk 5 Tahun Golden Visa",
  "q.stay_permit_code.opt.E33F": "E33F — Visa Rumah Kedua Lansia untuk 1 Tahun",
  "q.stay_permit_code.opt.E33G": "E33G — Visa Rumah Kedua Pekerja Jarak Jauh",
  "why.stay_permit_code":
    "Kami memakai kode persis seperti yang tercetak pada izin Anda. Kode ini tidak pernah ditebak dari nama izin.",

  "q.renewal_paid": "Apakah Anda sudah membayar perpanjangan izin tinggal ini?",
  "q.renewal_paid.hint":
    "Jawab soal pembayaran, bukan berkas — ini terpisah dari apakah perpanjangan sudah diserahkan.",
  "why.renewal_paid":
    "Perpanjangan dianggap telah diserahkan begitu pembayaran dilakukan, bukan begitu dokumen diserahkan — pemegang izin yang sedang dalam proses perpanjangan tetap berada pada izin yang mereka perpanjang, sama seperti pemegang izin aktif lainnya.",

  "q.overstay_days": "Berapa hari overstay yang aktif saat ini?",
  "q.overstay_days.hint":
    "Masukkan 0 jika tidak ada overstay aktif. Jangan masukkan riwayat overstay lama di sini.",
  "q.overstay_days.label": "Overstay saat ini",
  "why.overstay_days":
    "Jumlah hari overstay ditanyakan tersendiri karena sangat memengaruhi pilihan yang tersedia. Jumlah ini tidak pernah dihitung dari tanggal berakhir.",
  "q.wants_onshore_conversion":
    "Apakah Anda ingin mengubah status tanpa meninggalkan Indonesia?",
  "q.wants_onshore_conversion.hint":
    "Jawab tentang proses yang Anda inginkan, bukan apakah proses itu akan disetujui.",
  "q.wants_onshore_conversion.offshore":
    "Setelah berada di Indonesia, apakah Anda berencana beralih ke izin lain tanpa meninggalkan Indonesia?",
  "q.wants_onshore_conversion.offshore.hint":
    "Jawab tentang proses yang Anda rencanakan setelah tiba, bukan apakah proses itu akan disetujui.",
  "why.wants_onshore_conversion":
    "Jawaban ya atau tidak Anda menunjukkan bagaimana Anda berencana melanjutkan. Jawaban ini dapat mengubah pertanyaan berikutnya dan mengecualikan visa yang tidak dapat dialihkan di dalam Indonesia.",
  "q.application_channel":
    "Kanal permohonan mana yang benar-benar Anda jalani?",
  "q.application_channel.hint":
    "Pilih hanya kanal yang sudah dikonfirmasi untuk kasus Anda, atau pilih Tidak yakin.",
  "q.application_channel.opt.OFFSHORE":
    "Mengajukan setelah meninggalkan Indonesia",
  "q.application_channel.opt.ONSHORE_CONVERSION": "Konversi status onshore",
  "q.application_channel.opt.STATUS_BRIDGING": "Proses status bridging",
  "why.application_channel":
    "Kami memakai kanal yang Anda pilih apa adanya. Kanal tidak pernah ditetapkan dari tanggal Anda.",
  "q.application_channel.conflict":
    "Kanal ini tidak sesuai dengan jawaban Anda sebelumnya tentang mengubah status tanpa meninggalkan Indonesia. Kembali dan perbaiki salah satu dari kedua jawaban — kami tidak akan menebak mana yang benar.",

  "q.nationalities": "Kewarganegaraan apa yang tercantum di paspor Anda?",
  "q.nationalities.hint": "Pilih setiap negara paspor Anda.",
  "q.nationalities.label": "Negara paspor",
  "why.nationalities":
    "Kewarganegaraan diperiksa persis seperti yang Anda berikan. Beberapa kewarganegaraan tetap dipisahkan dan tidak pernah ditebak.",
  "q.birth_date": "Kapan tanggal lahir Anda?",
  "q.birth_date.hint":
    "Tanggal lahir Anda diperiksa terhadap batas usia visa dan menentukan apakah kami perlu bertanya tentang orang tua atau wali.",
  "q.birth_date.label": "Tanggal lahir",
  "why.birth_date":
    "Beberapa visa memiliki batas usia. Kami memeriksa usia Anda terhadap batas tersebut.",
  "q.guardian_consent":
    "Apakah orang tua atau wali sah mengisi ini bersama Anda?",
  "q.guardian_consent.help":
    "Kami menanyakan ini karena pemohon berusia di bawah 18 tahun. Kami hanya mencatat jawaban Anda atas pertanyaan ini — tanpa nama, tanpa dokumen, tanpa data kontak.",
  "why.guardian_consent":
    "Tanggal lahir menunjukkan pemohon berusia di bawah 18 tahun, jadi kami menanyakan apakah orang tua atau wali sah hadir. Tanpa mereka, alat ini tidak menyebutkan visa.",
  "q.retirement_age_notice":
    "Jalur visa pensiun yang diperiksa di sini mensyaratkan pemohon berusia minimal 55 tahun. Berdasarkan tanggal lahir yang Anda masukkan, usia Anda belum 55 tahun.",
  "q.retirement_age_notice.hint":
    "Anda berusia 55 tahun pada {{date}}. Anda tetap dapat melanjutkan untuk melihat hasil resminya, atau melihat jalur lain.",
  "q.retirement_age_notice.other_routes": "Pilihan lain",
  "q.retirement_age_notice.opt.continue": "Lanjutkan ke hasil resminya",
  "q.retirement_age_notice.opt.second_home": "Lihat Second Home",
  "q.retirement_age_notice.opt.change": "Ubah jawaban saya",

  "lane.expired.notice":
    "Izin tinggal Anda sudah berakhir. Kami tetap memeriksa pilihan Anda; silakan bicarakan langkah berikutnya dengan konsultan Bali Zero.",
  "lane.urgent.notice":
    "Izin tinggal Anda berakhir hari ini atau dalam dua hari ke depan. Kami tetap memeriksa pilihan Anda, tetapi mohon hubungi konsultan Bali Zero hari ini.",
  "lane.bridging.notice":
    "Tanggal yang Anda masukkan tinggal tujuh hari atau kurang. Kami tetap memeriksa pilihan Anda; segera bicarakan langkah berikutnya dengan konsultan Bali Zero.",
  "lane.extend.notice":
    "Anda masih punya waktu untuk membandingkan perpanjangan izin tinggal dan alih status.",
  "lane.planning.notice":
    "Waktu masih longgar — ini perencanaan, bukan hal mendesak.",

  "q.category": "Apa tujuan Anda ke Indonesia?",
  "q.category.hint":
    "Pilih yang paling mendekati — bisa diperjelas berikutnya.",
  "why.category":
    "Arah tujuan Anda menentukan pertanyaan berikutnya dan visa mana yang dapat sesuai dengan rencana Anda.",
  "q.category.opt.tourism": "Wisata & kunjungan singkat",
  "q.category.opt.business": "Bisnis (tanpa bekerja)",
  "q.category.opt.work": "Kerja & ketenagakerjaan",
  "q.category.opt.invest": "Investasi & golden visa",
  "q.category.opt.remote": "Pekerja remote",
  "q.category.opt.family": "Keluarga & pernikahan",
  "q.category.opt.retirement": "Pensiun",
  "q.category.opt.second_home": "Second Home",
  "q.category.opt.study": "Studi",
  "q.category.opt.diaspora": "Diaspora & eks-WNI",
  "q.category.opt.other": "Sukarelawan atau kegiatan lain",

  "q.boolean.yes": "Ya",
  "q.boolean.no": "Tidak",
  "q.boolean.check_evidence": "Saya perlu memeriksa",
  "outcome.family_initial_title": "Permohonan visa awal",
  "outcome.family_change_title": "Alih status izin tinggal di Indonesia",
  "outcome.family_change_check":
    "Tanyakan kepada Imigrasi apakah Izin Tinggal Kunjungan (ITK) Anda bisa dialihkan menjadi Izin Tinggal Terbatas (ITAS) dan dokumen keluarga apa saja yang diperlukan.",
  "outcome.family_change_source":
    "Lihat persyaratan alih status di situs Imigrasi",
  "outcome.family_method_title": "Periksa cara pengajuan",
  "outcome.family_method_check":
    "Sampaikan kepada Imigrasi izin tinggal yang Anda miliki. Tanyakan cara pengajuan dan dokumen keluarga yang sesuai dengan kondisi Anda.",
  "outcome.family_filing_statement":
    "Sebelum mengajukan permohonan, siapkan rekening koran tiga bulan terakhir atas nama Anda atau sponsor dengan saldo minimal USD 2.000.",
  "outcome.family_filing_child":
    "Imigrasi juga meminta surat keterangan nikah atau buku nikah orang tua.",
  "outcome.family_filing_parent":
    "Imigrasi juga meminta akta kelahiran yang menunjukkan hubungan dengan anak Anda.",
  "outcome.family_filing_source": "Lihat persyaratan dokumen di situs Imigrasi",
  "outcome.check_foreign_agreement":
    "Periksa nama perusahaan dan negara tempat perusahaan terdaftar dalam perjanjian kerja. Anda dapat memperbarui jawaban setelah memeriksanya.",
  "outcome.check_golden_permit":
    "Mintalah anggota keluarga Anda memeriksa status Golden Visa pada izin tinggal atau surat persetujuannya. Anda dapat memperbarui jawaban setelah memeriksanya.",
  "q.boolean.not_applicable": "Tidak berlaku",
  "q.trip_scope": "Apakah ini satu-satunya tujuan perjalanan Anda?",
  "q.trip_scope.hint":
    "Pilih beberapa jika kerja, keluarga, studi, bisnis, atau tujuan lain saling tumpang tindih.",
  "q.trip_scope.opt.single": "Ya — satu tujuan utama",
  "q.trip_scope.opt.multiple": "Tidak — dua tujuan atau lebih tumpang tindih",
  "why.trip_scope":
    "Jika tujuan Anda tumpang tindih, hasil Anda mencatatnya agar Anda dapat membahasnya dengan konsultan Bali Zero.",
  "q.entry_pattern": "Bagaimana Anda berencana masuk ke Indonesia?",
  "q.entry_pattern.hint": "Pilih pola yang benar-benar Anda rencanakan.",
  "q.entry_pattern.opt.SINGLE": "Satu kali masuk",
  "q.entry_pattern.opt.MULTIPLE": "Lebih dari satu kali masuk",
  "why.entry_pattern":
    "Pilihan masuk satu kali atau berkali-kali kami pakai persis seperti yang Anda pilih.",

  "q.sponsor_category":
    "Siapa yang mensponsori masa tinggal Anda di Indonesia?",
  "q.sponsor_category.hint":
    "Pilih pihak yang menyediakan atau menjamin izin Anda, bukan yang membiayai kebutuhan sehari-hari Anda.",
  "q.sponsor_category.opt.NONE":
    "Tidak ada sponsor — saya memenuhi syarat sendiri",
  "q.sponsor_category.opt.INDIVIDUAL":
    "Suami atau istri, anggota keluarga lain, atau penjamin pribadi",
  "q.sponsor_category.opt.EMPLOYER": "Pemberi kerja — perusahaan di Indonesia",
  "q.sponsor_category.opt.EDUCATION": "Institusi pendidikan",
  "q.sponsor_category.opt.INVESTMENT": "Investasi atau perusahaan milik saya",
  "q.sponsor_category.opt.GOVERNMENT": "Instansi pemerintah",
  "why.sponsor_category":
    "Siapa yang mensponsori Anda dapat menentukan pertanyaan lanjutan yang kami ajukan dan visa mana yang sesuai dengan situasi Anda.",

  "q.sponsor_government_invitation":
    "Apakah Anda memiliki undangan tertulis dari instansi pemerintah pusat Indonesia yang diberikan kepada Anda sebagai tenaga ahli?",
  "q.sponsor_government_invitation.hint":
    "Jawab tidak jika undangan belum tertulis, atau tidak berasal dari instansi pemerintah pusat Indonesia.",
  "why.sponsor_government_invitation":
    "Hanya jawaban ya atau tidak Anda tentang undangan pemerintah yang dipakai di sini.",
  "q.sponsor_government_collaboration":
    "Apakah Anda memiliki komitmen kolaborasi yang terkonfirmasi dengan instansi atau lembaga pemerintah Indonesia, berdasarkan keahlian khusus Anda?",
  "q.sponsor_government_collaboration.hint":
    "Diskusi atau usulan yang belum dikonfirmasi dihitung sebagai tidak.",
  "why.sponsor_government_collaboration":
    "Hanya jawaban ya atau tidak Anda tentang kolaborasi pemerintah yang terkonfirmasi yang dipakai di sini.",
  "q.sponsor_world_figure_invitation":
    "Apakah Anda memiliki surat undangan dari instansi pemerintah pusat Indonesia yang mengundang Anda sebagai tokoh dunia — seseorang dengan reputasi internasional?",
  "q.sponsor_world_figure_invitation.hint":
    "Jawab ya hanya jika surat undangan tersebut berasal dari instansi pemerintah pusat Indonesia dan mengundang Anda dalam kapasitas tersebut.",
  "why.sponsor_world_figure_invitation":
    "Hanya jawaban ya atau tidak Anda tentang undangan sebagai tokoh dunia yang dipakai di sini.",
  "q.sponsor_diplomatic_household":
    "Apakah posisi ini berada di rumah tangga diplomat asing yang bertugas di Indonesia?",
  "q.sponsor_diplomatic_household.hint":
    "Jawab tidak jika Anda akan bekerja untuk pihak selain rumah tangga diplomat tersebut.",
  "why.sponsor_diplomatic_household":
    "Hanya jawaban ya atau tidak Anda tentang posisi di rumah tangga diplomat yang dipakai di sini.",
  "q.sponsor_trade_office":
    "Apakah penjamin Anda adalah kantor perwakilan dagang atau ekonomi asing di Indonesia?",
  "q.sponsor_trade_office.hint":
    "Jawab tidak jika penjamin Anda adalah jenis organisasi lain.",
  "why.sponsor_trade_office":
    "Hanya jawaban ya atau tidak Anda tentang penjamin berupa kantor perwakilan dagang yang dipakai di sini.",
  "q.business_activity": "Apa kegiatan utama Anda dalam perjalanan bisnis?",
  "q.business_activity.hint":
    "Jelaskan kegiatannya, bukan nama visa. Rapat, negosiasi, konferensi, dan penjajakan investasi dapat dinilai di sini; pelatihan atau kegiatan lain memerlukan konsultan Bali Zero.",
  "q.business_activity.opt.meetings": "Rapat bisnis atau pemeriksaan barang",
  "q.business_activity.opt.negotiation": "Negosiasi atau penandatanganan",
  "q.business_activity.opt.conference": "Konferensi atau pameran dagang",
  "q.business_activity.opt.exploring":
    "Survei lokasi atau studi kelayakan investasi",
  "q.business_activity.opt.exploring_meetings":
    "Survei investasi disertai rapat bisnis atau negosiasi",
  "q.business_activity.opt.training": "Memberi atau menerima pelatihan",
  "q.business_activity.opt.other": "Kegiatan bisnis lainnya",
  "why.business_activity":
    "Penjajakan investasi dinilai sebagai rencana investasi, dengan pertanyaannya sendiri. Untuk pelatihan atau kegiatan lain, alat ini tidak dapat menyebutkan visa; konsultan Bali Zero dapat membantu.",
  "q.business_sponsor_confirmed":
    "Apakah sponsor perusahaan atau penjamin sudah mengonfirmasi dukungan proses?",
  "q.business_sponsor_confirmed.hint":
    "Percakapan atau calon mitra belum berarti sponsor sudah dikonfirmasi.",
  "why.business_sponsor_confirmed":
    "Apakah sponsor Anda sudah mengonfirmasi dicatat sebagai jawaban ya atau tidak tersendiri.",

  "q.work_payer":
    "Apakah perusahaan berbadan hukum Indonesia yang mempekerjakan dan menggaji Anda di sini?",
  "q.work_payer.hint":
    "Bukan “apakah Anda butuh KITAS kerja” — tapi siapa yang benar-benar menggaji Anda.",
  "why.work_payer":
    "Apakah perusahaan yang terdaftar di Indonesia mempekerjakan dan menggaji Anda menentukan visa kerja atau visa kerja jarak jauh mana yang dapat sesuai.",
  "q.work_payer.opt.yes": "Ya, entitas Indonesia yang menggaji saya",
  "q.work_payer.opt.no": "Tidak, saya digaji dari luar negeri",

  "q.work_indonesia_compensation":
    "Apakah ada kompensasi untuk kegiatan ini yang berasal dari sumber Indonesia?",
  "q.work_indonesia_compensation.hint":
    "Jawab tentang sumber pembayaran, bukan mata uang atau rekening bank.",
  "why.work_indonesia_compensation":
    "Penghasilan dari sumber Indonesia dapat mengecualikan beberapa visa, jadi jawaban ini dapat mengubah visa yang sesuai. Kami menanyakan asal penghasilan Anda, bukan jumlahnya.",
  "q.work_sponsor_confirmed":
    "Apakah sponsor kerja Indonesia sudah mengonfirmasi dukungan proses?",
  "q.work_sponsor_confirmed.hint":
    "Percakapan atau calon pemberi kerja belum berarti sponsor sudah dikonfirmasi.",
  "why.work_sponsor_confirmed":
    "Hanya jawaban ya atau tidak Anda tentang konfirmasi sponsor yang dipakai di sini.",

  "q.remote_clients": "Di mana klien atau pemberi kerja Anda berada?",
  "q.remote_clients.hint":
    "Ini yang membedakan jalur pekerja remote dari jalur kerja biasa.",
  "why.remote_clients":
    "Kami hanya memakai apakah Anda melayani klien Indonesia. Hal ini tidak diasumsikan dari tempat tinggal Anda.",
  "q.remote_clients.opt.foreign":
    "Luar negeri — mereka menggaji saya dari luar Indonesia",
  "q.remote_clients.opt.indonesian":
    "Indonesia — saya secara efektif bekerja di sini",
  "q.remote_clients.opt.mixed": "Campuran keduanya",

  "q.remote_compensation":
    "Apakah ada kompensasi kerja remote yang berasal dari sumber Indonesia?",
  "q.remote_compensation.hint":
    "Pertanyaan ini menanyakan asal pembayaran, bukan jumlah penghasilan.",
  "why.remote_compensation":
    "Kami hanya memakai apakah ada bagian gaji Anda yang berasal dari sumber di Indonesia, bukan jumlahnya.",
  "q.remote_employer_country":
    "Di negara mana perusahaan pemberi kerja Anda terdaftar?",
  "q.remote_employer_country.hint":
    "Masukkan satu kode negara ISO dua huruf, misalnya IT.",
  "q.remote_employer_country.label": "Kode negara pemberi kerja",
  "why.remote_employer_country":
    "Untuk E33G, Anda harus memiliki perjanjian kerja dengan perusahaan yang didirikan di luar Indonesia. Anda dapat memeriksa informasi perusahaan dalam kontrak kerja Anda.",
  "q.remote_foreign_employment_agreement_confirmed":
    "Apakah Anda memiliki perjanjian kerja dengan perusahaan yang didirikan di luar Indonesia?",
  "why.remote_foreign_employment_agreement_confirmed":
    "Ini membedakan perjanjian kerja dari pekerjaan lepas untuk klien.",
  "q.remote_annual_income_usd":
    "Berapa gaji atau penghasilan tahunan Anda, dalam dolar AS?",
  "q.remote_annual_income_usd.hint":
    "Masukkan jumlah tahunan dalam dolar AS (angka bulat). Jika Anda dibayar dalam mata uang lain, masukkan nilai setaranya dalam dolar AS.",
  "q.remote_annual_income_usd.label": "Penghasilan tahunan",
  "why.remote_annual_income_usd":
    "Visa pekerja jarak jauh (E33G) memiliki persyaratan penghasilan tahunan. Jumlah ini digunakan persis seperti yang Anda masukkan.",
  "q.remote_pt_pma":
    "Apakah rencana kerja remote ini terikat pada komitmen PT PMA Indonesia?",
  "q.remote_pt_pma.hint":
    "Pilih ya hanya untuk komitmen nyata, bukan perusahaan yang mungkin dibentuk nanti.",
  "why.remote_pt_pma":
    "Komitmen PT PMA dapat mengecualikan visa pekerja jarak jauh, jadi jawaban ini dapat mengubah visa yang sesuai. Jawaban ya tidak berarti persetujuan.",

  "q.investment_vehicle": "Apa dasar konkret rencana Anda?",
  "q.investment_vehicle.hint":
    "Pilihan Anda menentukan jalur mana yang kami lihat dan pertanyaan apa yang muncul berikutnya.",
  "q.investment_vehicle.opt.pt_pma": "Komitmen PT PMA Indonesia",
  "q.investment_vehicle.opt.property": "Properti yang memenuhi syarat",
  "q.investment_vehicle.opt.bank_deposit": "Deposito bank atas nama saya",
  "q.investment_vehicle.opt.merit": "Prestasi, talenta, atau kontribusi publik",
  "q.investment_vehicle.opt.family": "Jalur terkait keluarga",
  "q.investment_vehicle.opt.capital_market":
    "Hanya investasi pasar modal: obligasi pemerintah Indonesia, saham perusahaan terbuka di Indonesia, atau reksa dana",
  "q.investment_vehicle.opt.undecided": "Saya belum memilih dasar",
  "why.investment_vehicle":
    "Properti atau deposito bank mengarah ke Visa Rumah Kedua. Pilihan Anda menentukan jalur yang kami periksa dan pertanyaan berikutnya.",
  "q.investment_currency":
    "Dalam mata uang apa Anda dapat berkomitmen pada jumlah investasi?",
  "q.investment_currency.hint":
    "Ini hanya menentukan pertanyaan jumlah berikutnya. Tidak ada angka yang dikonversi ke mata uang lain.",
  "q.investment_currency.opt.idr": "Rupiah Indonesia (IDR)",
  "q.investment_currency.opt.usd": "Dolar AS (USD)",
  "q.investment_currency.opt.still_unsure": "Saya belum bisa memastikan",
  "why.investment_currency":
    "Ini hanya memilih pertanyaan jumlah yang muncul berikutnya. Ini tidak pernah memilih jalur visa, dan tidak ada angka yang dikonversi ke mata uang lain.",
  "q.investment_pt_pma": "Apakah komitmen PT PMA sudah konkret?",
  "q.investment_pt_pma.hint":
    "Jawab tidak untuk ide, pembicaraan awal, atau rencana tanpa komitmen.",
  "why.investment_pt_pma":
    "Jawaban Anda dapat menentukan apakah visa investor sesuai dan pertanyaan apa yang muncul berikutnya. Tidak ada jumlah atau status yang diasumsikan dari jawaban ini.",
  "q.investment_capital_idr": "Berapa nilai komitmen modal investasi Anda?",
  "q.investment_capital_idr.hint":
    "Masukkan jumlah rupiah bulat yang tepat dan dapat Anda dukung dengan bukti.",
  "q.investment_capital_idr.label": "Komitmen modal investasi",
  "why.investment_capital_idr":
    "Jumlah dipakai persis seperti yang Anda masukkan. Tidak ada batas minimum yang ditampilkan atau diasumsikan di sini.",
  "q.investment_amount_usd":
    "Berapa nilai komitmen investasi Anda, dalam dolar AS?",
  "q.investment_amount_usd.hint":
    "Masukkan jumlah dolar bulat yang tepat dan dapat Anda dukung dengan bukti.",
  "q.investment_amount_usd.label": "Komitmen investasi",
  "why.investment_amount_usd":
    "Kami mencatat jumlahnya dalam mata uang yang Anda pilih. Tidak ada batas minimum yang ditampilkan atau diasumsikan di sini, dan tidak ada yang dikonversi.",
  "q.investment_paid_up_capital_idr":
    "Berapa modal disetor yang sudah terdokumentasi?",
  "q.investment_paid_up_capital_idr.hint":
    "Masukkan jumlah rupiah bulat; pilih Tidak yakin daripada memperkirakan.",
  "q.investment_paid_up_capital_idr.label": "Modal disetor terdokumentasi",
  "why.investment_paid_up_capital_idr":
    "Kami memakai jumlah persis yang Anda berikan, dipisahkan dari modal investasi yang Anda rencanakan.",
  "q.investment_sponsoring_company_confirmed":
    "Apakah perusahaan Indonesia tempat Anda memiliki saham secara pribadi sudah mengonfirmasi bahwa perusahaan itu akan menjadi penjamin permohonan visa ini?",
  "q.family_spouse_application_support_confirmed":
    "Apakah pasangan WNI Anda bersedia memberikan surat permohonan visa untuk pengajuan E31A Anda?",
  "q.family_spouse_application_support_confirmed.opt.yes":
    "Ya, pasangan saya sudah bersedia memberikan surat permohonan",
  "q.family_spouse_application_support_confirmed.opt.no":
    "Pasangan saya sudah menyatakan tidak bersedia",
  "q.family_spouse_application_support_confirmed.opt.pending":
    "Saya masih menunggu jawaban atau belum bertanya",
  "why.family_spouse_application_support_confirmed":
    "Pengajuan E31A memerlukan surat permohonan visa dari pasangan WNI Anda.",
  "q.investment_sponsoring_company_confirmed.opt.yes":
    "Ya, perusahaan sudah mengonfirmasi kesediaannya",
  "q.investment_sponsoring_company_confirmed.opt.no":
    "Perusahaan sudah menyatakan tidak bersedia menjadi sponsor",
  "q.investment_sponsoring_company_confirmed.opt.unconfirmed":
    "Saya masih menunggu jawaban atau belum bertanya",
  "q.investment_sponsoring_company_confirmed.conflict":
    "Anda memilih tidak ada sponsor, tetapi juga menyatakan perusahaan sudah bersedia menjadi sponsor. Periksa pilihan sponsor atau ubah jawaban tentang perusahaan.",
  "q.investment_sponsoring_company_confirmed.edit_sponsor":
    "Ubah jenis sponsor",
  "why.investment_sponsoring_company_confirmed":
    "Untuk jalur investor E28A, perusahaan tempat Anda memiliki saham harus bersedia menjadi penjamin permohonan Anda.",
  "q.investment_own_shareholding_idr":
    "Berapa nilai saham yang Anda miliki secara pribadi di perusahaan Indonesia tersebut, dalam rupiah?",
  "q.investment_own_shareholding_idr.hint":
    "Masukkan jumlah rupiah bulat untuk saham milik Anda sendiri saja, bukan modal seluruh perusahaan.",
  "q.investment_own_shareholding_idr.label": "Nilai saham milik Anda",
  "why.investment_own_shareholding_idr":
    "Visa Investor melihat saham yang Anda miliki sendiri di perusahaan penjamin, tidak hanya modal perusahaan.",
  "q.investment_role": "Peran apa yang akan Anda pegang di perusahaan?",
  "q.investment_role.hint": "Pilih deskripsi peran yang tepat.",
  "q.investment_role.opt.SHAREHOLDER_DIRECTOR": "Pemegang saham dan direktur",
  "q.investment_role.opt.SHAREHOLDER_COMMISSIONER":
    "Pemegang saham dan komisaris",
  "q.investment_role.opt.EMPLOYEE": "Karyawan",
  "q.investment_role.opt.NO_OPERATIONAL_ROLE": "Tanpa peran operasional",
  "q.investment_role.opt.OTHER": "Peran lain",
  "why.investment_role":
    "Peran yang Anda pilih dipakai persis seperti pilihan Anda.",
  "q.investment_establishes_company":
    "Apakah Anda akan mendirikan perusahaan di Indonesia sebagai bagian dari investasi ini?",
  "q.investment_establishes_company.hint":
    "Kantor cabang atau anak perusahaan yang didirikan di Indonesia, termasuk milik perusahaan di luar negeri, dihitung sebagai perusahaan. Jawab tidak jika investasi ini tidak melibatkan pendirian perusahaan di Indonesia.",
  "why.investment_establishes_company":
    "Hanya jawaban ya atau tidak Anda tentang pendirian perusahaan yang dipakai di sini.",
  "q.investment_foreign_branch":
    "Apakah Anda mendirikan kantor cabang atau anak perusahaan dari perusahaan yang sudah ada di luar Indonesia?",
  "q.investment_foreign_branch.hint":
    "Jawab tidak jika perusahaan tersebut belum ada di luar Indonesia.",
  "why.investment_foreign_branch":
    "Hanya jawaban ya atau tidak Anda tentang kantor cabang atau anak perusahaan dari perusahaan asing yang dipakai di sini.",
  "q.investment_ikn_subsidiary":
    "Apakah kantor cabang atau anak perusahaan dari perusahaan di luar Indonesia yang Anda dirikan akan berlokasi di Ibu Kota Nusantara (IKN)?",
  "q.investment_ikn_subsidiary.hint":
    "Jawab tidak untuk perusahaan yang berlokasi di tempat lain di Indonesia.",
  "why.investment_ikn_subsidiary":
    "Hanya jawaban ya atau tidak Anda tentang kantor cabang atau anak perusahaan di IKN yang dipakai di sini.",
  "q.investment_capital_market_only":
    "Apakah investasi Anda hanya ditempatkan pada obligasi pemerintah Indonesia, saham perusahaan terbuka di Indonesia, atau reksa dana, tanpa mendirikan perusahaan?",
  "q.investment_capital_market_only.hint":
    "Jawab tidak jika sebagian investasi ditempatkan pada instrumen lain.",
  "why.investment_capital_market_only":
    "Hanya jawaban ya atau tidak Anda tentang investasi yang hanya di pasar modal yang dipakai di sini.",
  "q.investment_meets_threshold":
    "Dapatkah Anda memenuhi batas minimum yang ditetapkan halaman resmi keimigrasian untuk visa yang Anda pertimbangkan?",
  "q.investment_meets_threshold.hint":
    "Untuk jalur perusahaan, cabang, atau anak perusahaan, halaman resmi meminta komitmen dalam 90 hari sejak masuk ke Indonesia; untuk investasi pasar modal, halaman resmi meminta bukti bahwa Anda sudah memilikinya. Jika Anda tidak mengetahui batas minimum tersebut, jawab tidak: Oracle tidak pernah menganggapnya terpenuhi.",
  "why.investment_meets_threshold":
    "Hanya jawaban ya atau tidak Anda yang dipakai di sini. Tidak ada jumlah yang ditampilkan atau diasumsikan di sini.",
  // Rendered AFTER the number (QuestionScreen suffix span): "Rp" would read "10.000.000.000 Rp".
  "q.unit.idr": "IDR",
  "q.unit.usd": "USD",
  "q.unit.usd_month": "USD per bulan",
  "q.unit.usd_year": "USD per tahun",

  "q.family_relation": "Apa hubungan sponsor dengan Anda?",
  "q.family_relation.hint": "Pilih hubungan yang dapat dibuktikan.",
  "q.family_relation.opt.SPOUSE": "Pasangan saya (suami atau istri)",
  "q.family_relation.opt.CHILD": "Anak saya",
  "q.family_relation.opt.PARENT": "Orang tua saya",
  "q.family_relation.opt.SIBLING": "Saudara kandung saya",
  "q.family_relation.opt.DEPENDENT":
    "Anggota keluarga lain yang ditanggung sponsor",
  "q.family_relation.opt.STEPCHILD":
    "Orang tua tiri saya (saya anak tiri sponsor)",
  "q.family_relation.opt.OTHER": "Hubungan lain",
  "why.family_relation":
    "Hubungan yang Anda pilih dipakai persis seperti pilihan Anda.",
  "q.marital_status": "Apa status perkawinan Anda saat ini?",
  "q.marital_status.hint": "Pilih status hukum Anda saat ini.",
  "q.marital_status.opt.SINGLE": "Belum menikah",
  "q.marital_status.opt.MARRIED": "Menikah",
  "q.marital_status.opt.DIVORCED": "Bercerai",
  "q.marital_status.opt.WIDOWED": "Duda atau janda",
  "q.marital_status.opt.OTHER": "Status lain",
  "why.marital_status":
    "Status pernikahan Anda dipakai persis seperti pilihan Anda.",
  "q.family_sponsor_nationalities":
    "Kewarganegaraan apa yang tercantum di paspor sponsor Anda?",
  "q.family_sponsor_nationalities.hint":
    "Pilih setiap negara paspor. Jawaban tetap terpisah dari kewarganegaraan Anda.",
  "q.family_sponsor_nationalities.label": "Negara paspor sponsor",
  "why.family_sponsor_nationalities":
    "Kewarganegaraan sponsor ditanyakan terpisah dan tidak pernah disalin dari paspor Anda.",
  "q.family_sponsor_status_code":
    "Izin tinggal apa yang saat ini dimiliki sponsor Anda?",
  "q.family_sponsor_status_code.hint":
    "Pilih opsi yang tertera di kartu KITAS/KITAP sponsor Anda — ini menanyakan izin sponsor Anda, bukan status Anda sendiri. Pilih “Saya tidak yakin” jika tidak dapat memastikannya.",
  "why.family_sponsor_status_code":
    "Memastikan sponsor Anda sudah memiliki izin tinggal yang memenuhi syarat sebelum kami menyebutkan produk visa keluarga untuk Anda.",
  "q.family_sponsor_golden_visa_confirmed":
    "Apakah sponsor Anda memegang Golden Visa?",
  "why.family_sponsor_golden_visa_confirmed":
    "Kelayakan keluarga berbeda untuk sponsor Golden Visa.",
  "q.family_sponsor_permit_basis":
    "Apa dasar izin tinggal sponsor Anda sendiri?",
  "q.family_sponsor_permit_basis.hint":
    "Pilih yang paling sesuai dengan tujuan izin tinggal sponsor Anda di Indonesia.",
  "q.family_sponsor_permit_basis.opt.EXPERT": "Tenaga ahli",
  "q.family_sponsor_permit_basis.opt.WORKER": "Pekerja (disponsori)",
  "q.family_sponsor_permit_basis.opt.MARITIME_CREW": "Awak kapal",
  "q.family_sponsor_permit_basis.opt.CLERGY": "Rohaniwan",
  "q.family_sponsor_permit_basis.opt.FOREIGN_INVESTMENT": "Investor asing",
  "q.family_sponsor_permit_basis.opt.SCIENTIFIC_RESEARCH": "Peneliti",
  "q.family_sponsor_permit_basis.opt.EDUCATION": "Pelajar",
  "q.family_sponsor_permit_basis.opt.FAMILY_REUNIFICATION":
    "Penyatuan keluarga",
  "q.family_sponsor_permit_basis.opt.REPATRIATION":
    "Repatriasi (eks warga negara Indonesia)",
  "q.family_sponsor_permit_basis.opt.SECOND_HOME": "Pemegang visa Second Home",
  "q.family_sponsor_permit_basis.opt.MEDICAL_TREATMENT": "Pengobatan medis",
  "q.family_sponsor_permit_basis.opt.WORKING_HOLIDAY": "Working holiday",
  "q.family_sponsor_permit_basis.opt.OTHER": "Dasar lain",
  "why.family_sponsor_permit_basis":
    "Beberapa dasar izin tinggal tidak dapat menjadi dasar bagi izin keluarga. Alat ini tidak dapat memeriksa jawaban Anda secara otomatis; Anda dapat membahasnya dengan konsultan Bali Zero.",
  "q.family_marriage_registered": "Apakah pernikahan tercatat secara resmi?",
  "q.family_marriage_registered.hint":
    "Jika sponsor Anda adalah orang tua, pertanyaan ini mengenai pernikahan orang tua Anda. Pilih Tidak berlaku jika hubungan keluarga tidak melibatkan pernikahan.",
  "why.family_marriage_registered":
    "Kami memakai jawaban Anda apa adanya — ya, tidak, atau tidak tahu. Status pencatatan pernikahan tidak diasumsikan.",
  "q.family_stepchild_marriage_certificate_confirmed":
    "Dapatkah Anda memberikan akta nikah orang tua WNI Anda dan pasangan WNA-nya?",
  "q.family_stepchild_marriage_certificate_confirmed.hint":
    "Ini adalah akta nikah untuk pernikahan campuran WNI-WNA yang menjadi dasar hubungan anak tiri.",
  "why.family_stepchild_marriage_certificate_confirmed":
    "Kami menanyakan dokumen ini secara langsung; jawaban Anda dicatat sebagai jawaban ya atau tidak tersendiri.",
  "q.family_stepchild_birth_certificate_confirmed":
    "Dapatkah Anda memberikan akta lahir anak tiri?",
  "q.family_stepchild_birth_certificate_confirmed.hint":
    "Akta lahir sebaiknya menunjukkan orang tua kandung yang merupakan bagian dari pernikahan campuran.",
  "why.family_stepchild_birth_certificate_confirmed":
    "Bukti akta lahir dicatat sebagai jawaban ya atau tidak tersendiri.",
  "q.family_sponsor_confirmed":
    "Apakah sponsor keluarga sudah mengonfirmasi dukungan proses?",
  "q.family_sponsor_confirmed.general":
    "Apakah penjamin Anda sudah bersedia mendukung permohonan ini?",
  "q.family_sponsor_confirmed.general.hint":
    "Pilih Ya hanya jika penjamin sudah menyatakan kesediaannya.",
  "q.family_sponsor_confirmed.hint":
    "Pilih ya hanya setelah sponsor menyetujuinya.",
  "why.family_sponsor_confirmed":
    "Konfirmasi sponsor dicatat sebagai jawaban ya atau tidak tersendiri.",
  "q.retirement_penjamin_confirmed":
    "Apakah Anda sudah memiliki penjamin — biro visa berlisensi atau seseorang di Indonesia — yang akan mensponsori KITAS pensiun Anda?",
  "q.retirement_penjamin_confirmed.hint":
    "Jika belum, Bali Zero dapat bertindak sebagai penjamin Anda.",
  "why.retirement_penjamin_confirmed":
    "Konfirmasi penjamin dicatat sebagai jawaban ya atau tidak tersendiri.",

  "q.retirement_basis": "Dasar mana yang dapat Anda buktikan saat ini?",
  "q.retirement_basis.hint":
    "Pilih dasar yang dapat Anda buktikan hari ini. Pilihan ini menentukan pertanyaan berikutnya.",
  "q.retirement_basis.opt.bank_deposit": "Deposito bank atas nama saya",
  "q.retirement_basis.opt.property": "Pengaturan properti",
  "q.retirement_basis.opt.passive_income":
    "Penghasilan atau tunjangan bulanan tetap",
  "q.retirement_basis.opt.family_sponsor":
    "Permohonan saya didukung oleh penjamin",
  "q.retirement_basis.opt.undecided": "Saya belum memilih dasar",
  "why.retirement_basis":
    "Pilihan Anda menentukan pertanyaan berikutnya dan visa pensiun mana yang dapat sesuai dengan situasi Anda.",
  "q.retirement_undecided_basis":
    "Yang mana dari berikut yang dapat Anda buktikan saat ini?",
  "q.retirement_undecided_basis.hint":
    "Pilih dasar yang dapat Anda dukung dengan bukti. Jika tidak ada yang berlaku, sampaikan saja — tidak diperlukan peninjauan orang untuk itu.",
  "q.retirement_undecided_basis.opt.deposit_or_income":
    "Deposito bank atau penghasilan atau tunjangan yang terdokumentasi",
  "q.retirement_undecided_basis.opt.family_sponsor":
    "Permohonan saya didukung oleh penjamin",
  "q.retirement_undecided_basis.opt.still_unsure":
    "Saya masih belum bisa memastikan",
  "why.retirement_undecided_basis":
    "Seperti pertanyaan dasar di atas, ini menentukan pertanyaan berikutnya.",
  "q.secondhome_basis":
    "Dasar Second Home mana yang dapat Anda buktikan saat ini?",
  "q.secondhome_basis.hint":
    "Pilih yang buktinya sudah Anda miliki sekarang. Gunakan Tidak yakin daripada menebak.",
  "q.secondhome_basis.opt.bank_deposit": "Deposito bank atas nama saya",
  "q.secondhome_basis.opt.property": "Properti yang memenuhi syarat",
  "why.secondhome_basis":
    "Pilihan Anda menentukan pertanyaan bukti berikutnya. Dasar yang tidak Anda pilih tidak dihitung dalam rencana Anda; yang kami pakai adalah bukti yang Anda berikan.",
  "q.secondhome_deposit_usd": "Berapa deposito bank yang dapat Anda buktikan?",
  "q.secondhome_deposit_usd.hint":
    "Masukkan jumlah dolar bulat yang tepat; pilih Tidak yakin daripada memperkirakan.",
  "q.secondhome_deposit_usd.label": "Deposito bank terdokumentasi",
  "why.secondhome_deposit_usd":
    "Kami memakai jumlah persis yang Anda berikan. Tidak ada ambang batas yang ditampilkan di sini.",
  "q.secondhome_state_bank": "Apakah deposito berada di bank BUMN Indonesia?",
  "q.secondhome_state_bank.hint": "Jawab berdasarkan dokumen bank.",
  "why.secondhome_state_bank":
    "Jawaban ya atau tidak Anda dicatat terpisah dari jumlah deposito.",
  "q.secondhome_own_name": "Apakah seluruh deposito atas nama Anda sendiri?",
  "q.secondhome_own_name.hint":
    "Jangan gabungkan rekening atau pemilik rekening.",
  "why.secondhome_own_name":
    "Jawaban ya atau tidak Anda dicatat terpisah. Kami tidak pernah mengasumsikan kepemilikan.",
  "q.secondhome_property_title":
    "Jenis hak atas properti Indonesia apa yang dapat Anda buktikan?",
  "q.secondhome_property_title.hint":
    "Berdasarkan Permenkumham 22/2023, hanya unit rumah susun atau apartemen yang telah selesai dengan hak pakai atas satuan rumah susun atas nama Anda sendiri yang memenuhi syarat jalur properti Second Home. Vila, tanah sewa (leasehold) atau hak milik, HGB, dan unit inden (off-plan) tidak memenuhi syarat.",
  "q.secondhome_property_title.opt.completed_strata":
    "Apartemen atau rumah susun selesai dibangun dengan hak pakai atas satuan rumah susun",
  "q.secondhome_property_title.opt.non_qualifying_leasehold_villa_offplan":
    "Vila, tanah sewa (leasehold) atau hak milik, HGB, atau unit inden (off-plan)",
  "why.secondhome_property_title":
    "Berdasarkan Permenkumham 22/2023, hanya unit rumah susun selesai dibangun dengan hak pakai atas satuan rumah susun yang memenuhi syarat jalur properti Second Home. Memilih jenis properti lain mencatat nilai properti yang memenuhi syarat sebesar nol dan melewati pertanyaan jumlah dolar.",
  "q.secondhome_property_value_usd":
    "Berapa nilai properti yang dapat Anda buktikan untuk rencana ini?",
  "q.secondhome_property_value_usd.hint":
    "Masukkan nilai dolar bulat yang didukung dokumen.",
  "q.secondhome_property_value_usd.label": "Nilai properti terdokumentasi",
  "why.secondhome_property_value_usd":
    "Kami mencatat nilai persis yang Anda berikan. Kepemilikan dan bentuk penguasaan tidak diasumsikan.",
  "q.secondhome_passive_income_usd":
    "Berapa penghasilan atau tunjangan bulanan yang dapat Anda buktikan?",
  "q.secondhome_passive_income_usd.hint":
    "Imigrasi meminta bukti dokumen penghasilan atau tunjangan. Masukkan jumlah bulanan dolar bulat yang tepat.",
  "q.secondhome_passive_income_usd.label":
    "Penghasilan atau tunjangan terdokumentasi",
  "why.secondhome_passive_income_usd":
    "Jumlah bulanan dipakai persis seperti yang Anda masukkan dan tidak pernah diperkirakan dari aset.",

  "q.study_level": "Tingkat studi apa yang Anda rencanakan?",
  "q.study_level.hint": "Pilih tingkat yang ditunjukkan oleh institusi.",
  "q.study_level.opt.PRIMARY": "Sekolah dasar",
  "q.study_level.opt.SECONDARY": "Sekolah menengah",
  "q.study_level.opt.VOCATIONAL": "Program vokasi",
  "q.study_level.opt.UNDERGRADUATE": "Sarjana",
  "q.study_level.opt.POSTGRADUATE": "Pascasarjana",
  "q.study_level.opt.RESEARCH": "Riset",
  "q.study_level.opt.OTHER": "Tingkat lain",
  "why.study_level": "Tingkat studi Anda dipakai persis seperti pilihan Anda.",
  "q.study_admission_confirmed":
    "Apakah institusi Indonesia sudah mengonfirmasi penerimaan Anda?",
  "q.study_admission_confirmed.hint":
    "Permohonan yang masih diproses belum berarti penerimaan terkonfirmasi.",
  "why.study_admission_confirmed":
    "Konfirmasi penerimaan dicatat sebagai jawaban ya atau tidak tersendiri.",
  "q.study_sponsor_confirmed":
    "Apakah institusi atau sponsor studi sudah mengonfirmasi dukungan?",
  "q.study_sponsor_confirmed.hint":
    "Pilih ya hanya jika sponsor sudah menyetujui.",
  "why.study_sponsor_confirmed":
    "Konfirmasi sponsor dicatat terpisah dari penerimaan.",

  "q.diaspora_connection": "Apa hubungan Anda dengan Indonesia?",
  "q.study_context.unknown": "Saya belum tahu",
  "q.study_kek_campus":
    "Apakah kampus tempat Anda akan belajar berada di Kawasan Ekonomi Khusus (KEK) Pendidikan yang telah ditetapkan?",
  "q.study_kek_campus.hint":
    "Periksa alamat kampus tempat Anda akan belajar. Satu perguruan tinggi dapat memiliki kampus di dalam dan di luar kawasan tersebut.",
  "q.study_formal_exchange":
    "Apakah sekolah atau perguruan tinggi penerima sudah mengonfirmasi bahwa Anda akan mengikuti program pertukaran pelajar resmi?",
  "q.study_formal_exchange.hint":
    "Periksa surat penerimaan atau nominasi Anda. Kuliah reguler di luar negeri atau kursus singkat saja belum menunjukkan adanya pertukaran pelajar.",
  "education.review": "Dokumen program studi Anda perlu diperiksa",
  "education.intro":
    "Mintalah lembaga pendidikan penerima memeriksa rincian berikut sebelum Anda memilih visa untuk program ini.",
  "education.e30e.title": "E30E · Pendidikan di Kawasan Ekonomi Khusus",
  "education.e30e.unknown":
    "Tanyakan kepada lembaga pendidikan apakah kampus tempat Anda akan belajar berada di KEK Pendidikan yang telah ditetapkan.",
  "education.e30e.documents":
    "Periksa alamat kampus, surat penerimaan dan jaminan dari lembaga pendidikan di kawasan tersebut, serta surat rekomendasi dari administrator KEK.",
  "education.e30f.title": "E30F · Pertukaran pelajar resmi",
  "education.e30f.unknown":
    "Tanyakan kepada lembaga penerima apakah Anda diterima sebagai peserta pertukaran pelajar.",
  "education.e30f.documents":
    "Mintalah surat penerimaan yang mencantumkan nama program pertukaran, jenjang, dan masa studi. Siapkan surat nominasi jika ada dan pastikan siapa penjaminnya: lembaga pendidikan penerima atau warga negara Indonesia.",
  "education.classification": "Keputusan Menteri tentang Klasifikasi Visa",
  "education.kek_rule": "Persyaratan KEK Pendidikan, Pasal 23",
  "education.study_rule": "Persyaratan visa pendidikan, Pasal 42",
  "q.diaspora_connection.hint":
    "Pilih yang paling sesuai. Kewarganegaraan Anda ditanyakan secara terpisah.",
  "q.diaspora_connection.opt.former_wni": "Saya mantan warga negara Indonesia",
  "q.diaspora_connection.opt.descendant":
    "Saya keturunan warga negara Indonesia",
  "q.diaspora_connection.opt.dual":
    "Saya mungkin memiliki atau pernah memiliki lebih dari satu kewarganegaraan",
  "q.diaspora_connection.opt.family": "Hubungan saya melalui keluarga",
  "q.diaspora_connection.opt.other": "Hubungan lain",
  "why.diaspora_connection":
    "Jika Anda memilih jawaban tentang lebih dari satu kewarganegaraan atau ‘hubungan lain’, alat ini tidak dapat menyebutkan visa; Anda dapat membahas situasi Anda dengan konsultan Bali Zero.",
  "q.diaspora_documents": "Apakah Anda dapat membuktikan hubungan tersebut?",
  "q.diaspora_documents.hint":
    "Jangan unggah dokumen di sini; jawab hanya apakah bukti tersedia.",
  "why.diaspora_documents":
    "Jawaban ini tidak mengubah visa yang ditemukan alat ini untuk Anda.",

  "q.other_purpose": "Kegiatan mana yang paling dekat dengan rencana Anda?",
  "q.other_purpose.hint":
    "Pilih kegiatan yang Anda rencanakan. Untuk bantuan kemanusiaan atau kegiatan sukarela, Anda dapat memeriksa dokumen yang perlu disiapkan.",
  "q.other_purpose.opt.transit": "Transit",
  "q.other_purpose.opt.medical": "Perawatan atau pendampingan medis",
  "q.other_purpose.opt.volunteer": "Bantuan kemanusiaan atau kegiatan sukarela",
  "q.social.unknown": "Saya belum tahu",
  "q.social_activity": "Apa kegiatan Anda bersama pihak penerima di Indonesia?",
  "q.social_activity.opt.aid": "Memberikan bantuan kemanusiaan",
  "q.social_activity.opt.programme":
    "Mengikuti program sukarelawan yang terorganisasi",
  "q.social_activity.opt.different": "Kegiatan lain",
  "q.social_filing_sponsor":
    "Apakah penjamin sudah bersedia mengajukan permohonan visa Anda melalui akun eVisa Indonesia miliknya?",
  "q.social_filing_sponsor.hint":
    "Jawab berdasarkan pihak yang akan mengajukan permohonan. Undangan atau tempat tinggal saja belum membuktikan kesediaan menjadi penjamin.",
  "q.social_activity_letter":
    "Apakah Anda memiliki surat keterangan dari instansi pemerintah atau lembaga swasta yang merinci kegiatan dan perjalanan Anda di Indonesia?",
  "q.social_payment_source":
    "Siapa yang akan membayar Anda untuk kegiatan ini?",
  "q.social_payment_source.opt.indonesia":
    "Perorangan atau perusahaan di Indonesia, termasuk jika ada pihak lain yang juga membayar",
  "q.social_payment_source.opt.overseas": "Hanya pihak di luar Indonesia",
  "social.review.aid": "Bantuan kemanusiaan · Pemeriksaan dokumen C6",
  "social.review.programme": "Program sukarelawan · Periksa indeks pengajuan",
  "social.review.aid_detail":
    "Klasifikasi visa mencakup bantuan kemanusiaan dalam C6. Mintalah pemeriksa menelaah tugas, rencana perjalanan, dan dokumen lembaga penerima sebelum pengajuan.",
  "social.review.programme_detail":
    "Panduan nasional C6 mencakup kunjungan sosial. Kantor Imigrasi Jakarta Pusat mencantumkan C6B untuk program sukarelawan. Mintalah penjamin memastikan indeks yang digunakan Imigrasi untuk program Anda.",
  "social.review.unclear": "Pastikan jenis kegiatan bersama pihak penerima",
  "social.review.unclear_detail":
    "Mintalah nama program, rincian tugas, dan lokasi yang akan Anda kunjungi. Pemeriksa memerlukan informasi ini untuk menentukan jalur yang sesuai.",
  "social.review.pay": "Periksa pengaturan kerja dan pembayaran",
  "social.review.local":
    "Anda menyatakan akan menerima pembayaran dari perorangan atau perusahaan di Indonesia. C6 melarang penerimaan imbalan setempat atas pekerjaan Anda. Sebelum mulai, mintalah pemeriksaan tugas dan pembayaran untuk menentukan jalur kerja yang sesuai.",
  "social.review.overseas":
    "Anda menyatakan bahwa pembayaran hanya berasal dari luar Indonesia. Berikan perjanjian, identitas pihak pembayar, dan rincian tugas kepada pemeriksa agar pengaturan kerja dapat dinilai sebelum kegiatan dimulai.",
  "social.review.unknown_pay":
    "Tanyakan kepada pihak penerima apakah Anda akan menerima upah atau imbalan lain, siapa yang membayar, dan di mana pihak tersebut berkedudukan. Mintalah pemeriksaan sebelum kegiatan dimulai.",
  "social.review.sponsor_yes":
    "Siapkan konfirmasi bahwa penjamin akan mengajukan permohonan melalui akun eVisa terdaftarnya.",
  "social.review.sponsor_needed":
    "Pastikan siapa yang bersedia menjadi penjamin dan mengajukan permohonan melalui akun eVisa terdaftar. Hubungan keluarga saja belum membuktikan kesediaan tersebut.",
  "social.review.letter_yes":
    "Siapkan surat keterangan lembaga untuk pemeriksaan rincian tugas dan rencana perjalanan.",
  "social.review.letter_needed":
    "Mintalah surat keterangan dari instansi pemerintah atau lembaga swasta yang merinci kegiatan dan perjalanan Anda di Indonesia.",
  "social.review.limits":
    "C6 melarang penjualan barang atau jasa serta penerimaan imbalan atas pekerjaan dari perorangan atau perusahaan di Indonesia.",
  "social.source.national": "Imigrasi · Kunjungan sosial C6",
  "social.source.decree": "Klasifikasi visa · halaman 14–15",
  "social.source.programme": "Imigrasi Jakarta Pusat · Program sukarelawan C6B",
  "q.other_purpose.opt.religious": "Kegiatan keagamaan",
  "q.other_purpose.opt.arts_sport": "Seni atau olahraga",
  "q.other_purpose.opt.journalism": "Jurnalistik atau media",
  "q.other_purpose.opt.crew": "Awak transportasi",
  "q.other_purpose.opt.other": "Hal lain yang tidak tercantum",
  "q.other_purpose.opt.permit_transition":
    "Tetap di Indonesia selama permohonan izin tinggal baru diproses",
  "q.bridge_destination":
    "Kode izin tinggal baru apa yang tercantum pada tanda terima permohonan Anda?",
  "q.bridge_filing_receipt":
    "Apakah Anda memiliki bukti bahwa permohonan dan pembayaran izin tinggal peralihan dilakukan paling lambat tiga hari sebelum izin tinggal Anda berakhir?",
  "bridge.documents":
    "Siapkan izin tinggal saat ini, tanda terima permohonan izin baru, serta bukti pengajuan dan pembayaran izin peralihan yang mencantumkan tanggal. Imigrasi menerbitkannya dari dalam Indonesia untuk paling lama 60 hari. Izin berakhir jika Anda keluar dari Indonesia. Mintalah Imigrasi memeriksa tanggal dan status Anda sebelum mengandalkan izin ini.",
  "bridge.source": "Panduan Imigrasi tentang izin tinggal peralihan",
  "bridge.channel_conflict":
    "Anda memilih alih status biasa, lalu izin tinggal peralihan. Prosedur mana yang tercantum pada tanda terima permohonan Anda?",
  "outcome.review_named_answer": "Periksa jawaban Anda: {{question}}",
  "outcome.prepare_business_activity":
    "Untuk menilai kegiatan Anda, siapkan undangan atau agenda dan jelaskan tugas Anda serta siapa yang akan membayar Anda.",
  "outcome.prepare_investment":
    "Siapkan penawaran atau perjanjian yang menjelaskan investasi Anda. Konsultan dapat memeriksa jalur yang sesuai untuk jenis investasi tersebut.",
  "outcome.prepare_diaspora":
    "Untuk konsultasi, jelaskan hubungan Anda dengan Indonesia dan siapkan dokumen kewarganegaraan atau hubungan keluarga yang Anda miliki.",
  "outcome.prepare_activity":
    "Untuk konsultasi, jelaskan kegiatan Anda, lokasi dan pihak yang terlibat. Siapkan undangan atau rencana perjalanan jika ada.",
  "bridge.check_location":
    "Periksa jalur permohonan dengan Imigrasi. Izin tinggal peralihan hanya dapat diajukan dari dalam wilayah Indonesia.",
  "bridge.check_origin":
    "Minta Imigrasi memeriksa izin saat ini dan asal perolehannya. Pembelian visa kunjungan secara daring belum membuktikan bahwa visa tersebut adalah visa saat kedatangan.",
  "bridge.check_expiry":
    "Minta Imigrasi memeriksa tanggal berakhirnya izin dan tanggal tanda terima hari ini. Permohonan saja atau tagihan yang belum dibayar belum memastikan keabsahan izin tinggal.",
  "bridge.check_receipt":
    "Minta Imigrasi memeriksa tanda terima pengajuan dan pembayaran beserta tanggalnya sebelum mengandalkan izin tinggal peralihan.",
  "bridge.check_duration":
    "Sampaikan kepada Imigrasi berapa lama Anda perlu tinggal. Izin tinggal peralihan berlaku paling lama 60 hari dan tidak dapat diperpanjang.",
  "bridge.check_destination":
    "Cari kode izin tinggal baru pada tanda terima permohonan agar Imigrasi dapat memeriksa tujuan peralihan.",
  "why.other_purpose":
    "Transit dapat dinilai di sini. Untuk bantuan kemanusiaan dan kegiatan sukarela tersedia pemeriksaan dokumen. Konsultan Bali Zero dapat menilai kegiatan yang memerlukan pemeriksaan tersendiri.",
  "q.other_paid_activity": "Apakah ada bagian kegiatan ini yang dibayar?",
  "q.other_paid_activity.hint":
    "Kegiatan berbayar diperlakukan sebagai pekerjaan, jadi jawaban ya mengubah pertanyaan berikutnya.",
  "why.other_paid_activity":
    "Jawaban ya diperlakukan sebagai pekerjaan dan jawaban tidak sebagai kegiatan tidak berbayar; kedua jawaban menentukan visa mana yang dapat sesuai.",

  "q.stay_days": "Berapa hari Anda berencana tinggal?",
  "q.stay_days.hint":
    "Masukkan jumlah hari penuh yang direncanakan; angka ini bukan ambang hukum.",
  "q.stay_days.label": "Rencana masa tinggal",
  "q.stay_days.unit": "hari",
  "why.stay_days":
    "Kami memeriksa durasi persis yang Anda rencanakan, bukan menebak dari rentang yang luas.",

  "q.review_gate": "Ada hal lain yang perlu kami ketahui?",
  "q.review_gate.hint":
    "Centang semua yang berlaku. Setiap pilihan yang Anda centang tercermin dalam hasil Anda; beberapa, seperti catatan kriminal, membuat alat ini tidak menyebutkan visa apa pun dan konsultan Bali Zero dapat membantu.",
  "why.review_gate":
    "Riwayat keimigrasian Anda dapat memengaruhi pilihan Anda, dan semua yang Anda pilih dicatat dalam hasil Anda.",
  "q.review_gate.opt.none": "Tidak ada yang berlaku bagi saya",
  "q.review_gate.opt.flagged": "Satu atau lebih berlaku",
  "q.review_gate.item.none": "Tidak ada yang berlaku bagi saya",
  "q.review_gate.item.criminal_record": "Catatan kriminal, di mana pun",
  "q.review_gate.item.health_flag":
    "Kondisi kesehatan yang mungkin ditanyakan imigrasi",
  "q.review_gate.item.prior_refusal": "Penolakan visa sebelumnya",
  "q.review_gate.item.overstay": "Riwayat overstay",
  "q.review_gate.item.blacklist": "Masuk daftar hitam",
  "q.review_gate.item.immigration_investigation": "Pemeriksaan keimigrasian",
  "q.review_gate.item.pep_or_sanctions": "Kekhawatiran terkait PEP atau sanksi",
  "q.review_gate.item.source_of_funds_unclear":
    "Bukti sumber dana belum jelas atau belum lengkap",
  "q.review_gate.item.diplomatic_passport": "Paspor diplomatik",
  "q.review_gate.item.ambiguous_sponsor": "Calon sponsor belum jelas",
  "q.review_gate.item.activity_boundary":
    "Kegiatan yang direncanakan mungkin melintasi beberapa kategori",
  "q.review_gate.item.not_certain": "Saya tidak yakin soal semua di atas",
  "q.review_gate.none_selected": "Tidak ada yang berlaku bagi saya",

  "notsure.trigger": "Tidak yakin?",
  "assumption.in_indonesia":
    "Anda tidak yakin di mana posisi Anda, jadi kami mencatatnya sebagai hal yang belum dipastikan alih-alih menganggapnya. Anda dapat membahasnya dengan konsultan Bali Zero.",
  "assumption.permit_expiry":
    "Anda belum yakin kapan izin tinggal saat ini berakhir, jadi tidak ada tenggat yang diperkirakan.",
  "assumption.stay_days":
    "Anda belum yakin tentang rencana masa tinggal, jadi tidak ada durasi yang diperkirakan.",
  "assumption.work_payer":
    "Anda belum yakin siapa yang menggaji Anda, jadi hal ini belum dipastikan. Anda dapat membahasnya dengan konsultan Bali Zero.",
  "assumption.remote_clients":
    "Anda belum yakin di mana klien Anda berada, jadi hal ini belum dipastikan. Anda dapat membahasnya dengan konsultan Bali Zero.",
  "assumption.secondhome_deposit_usd":
    "Dalam penilaian ini, jumlah deposito bank yang belum dapat Anda konfirmasi dihitung sebagai nol. Anda dapat membahasnya dengan konsultan Bali Zero.",
  "assumption.secondhome_property_title":
    "Jika Anda belum yakin apakah properti tersebut memiliki hak pakai atas satuan rumah susun yang telah selesai atas nama Anda sendiri, penilaian ini menghitung nilai properti yang memenuhi syarat sebagai nol. Anda dapat membahasnya dengan konsultan Bali Zero.",
  "assumption.secondhome_property_value_usd":
    "Dalam penilaian ini, nilai properti yang belum dapat Anda konfirmasi dihitung sebagai nol. Anda dapat membahasnya dengan konsultan Bali Zero.",
  "assumption.secondhome_passive_income_usd":
    "Dalam penilaian ini, penghasilan atau tunjangan bulanan yang belum dapat Anda konfirmasi dihitung sebagai nol. Anda dapat membahasnya dengan konsultan Bali Zero.",
  "assumption.secondhome_state_bank":
    "Jika Anda belum yakin apakah deposito berada di bank BUMN Indonesia, penilaian ini memperlakukan jawaban tersebut sebagai “tidak”. Anda dapat membahasnya dengan konsultan Bali Zero.",
  "assumption.secondhome_own_name":
    "Jika Anda belum yakin apakah seluruh deposito atas nama Anda sendiri, penilaian ini memperlakukan jawaban tersebut sebagai “tidak”. Anda dapat membahasnya dengan konsultan Bali Zero.",
  "assumption.study_admission_confirmed":
    "Jika Anda belum yakin apakah penerimaan Anda sudah dikonfirmasi, penilaian ini memperlakukan jawaban tersebut sebagai “tidak”. Anda dapat membahasnya dengan konsultan Bali Zero.",
  "assumption.study_sponsor_confirmed":
    "Jika Anda belum yakin apakah sponsor studi sudah mengonfirmasi dukungannya, penilaian ini memperlakukan jawaban tersebut sebagai “tidak”. Anda dapat membahasnya dengan konsultan Bali Zero.",
  "assumption.diaspora_documents":
    "Jika Anda belum yakin apakah Anda dapat membuktikan hubungan tersebut dengan dokumen, jawaban Anda diperlakukan sebagai “tidak”. Anda dapat membahasnya dengan konsultan Bali Zero.",
  "assumption.retirement_basis":
    "Jika Anda belum yakin dasar mana yang dapat Anda buktikan dengan dokumen, dasar tersebut diperlakukan sebagai belum dipilih. Anda dapat membahasnya dengan konsultan Bali Zero.",
  "assumption.retirement_penjamin_confirmed":
    "Jika Anda belum yakin apakah Anda sudah memiliki penjamin, penilaian ini memperlakukan jawaban tersebut sebagai “tidak”; Bali Zero dapat bertindak sebagai penjamin Anda.",
  "assumption.generic":
    "Anda memilih “Tidak yakin” untuk “{{question}}”; tidak ada nilai yang diperkirakan.",

  "whyweask.trigger": "Mengapa kami tanyakan ini",
  "whyweask.trigger.aria": "Mengapa kami menanyakan pertanyaan ini",

  "back.button": "Kembali",
  "question.continue": "Lanjutkan",
  "question.invalid_country_codes":
    "Pilih negara dari daftar terverifikasi, atau pilih Tidak tercantum.",
  "question.country_picker.placeholder": "Pilih negara",
  "question.country_picker.search": "Cari negara",
  "question.country_picker.search_placeholder": "Ketik nama negara…",
  "question.country_picker.not_listed": "Lainnya / tidak tercantum",
  "question.country_picker.add": "Tambah negara",
  "question.country_picker.selected": "Negara terpilih",
  "question.country_picker.remove": "Hapus {{country}}",
  "question.country_picker.max":
    "Anda dapat menambahkan hingga {{count}} negara paspor. Hapus satu untuk memilih yang lain.",
  "question.whole_digits":
    "Masukkan bilangan bulat tanpa spasi, titik, atau koma.",
  "question.number_range":
    "Masukkan bilangan bulat dari {{min}} hingga {{max}}.",
  "question.single_line":
    "Teks berisi baris baru. Ganti seluruh angka dengan mengetik atau menempelkan angka saja.",
  "question.invalid_status_code":
    "Masukkan kode izin persis seperti di dokumen, hanya dengan huruf dan angka.",
  "restart.button": "Mulai ulang",
  "verdict.edit_answers": "Ubah jawaban",

  "tree.edit_aria": "Ubah jawaban: {{question}}",
  "tree.breadcrumb_label": "Cabang wawancara saat ini",
  "tree.framing": "Mulai",
  "tree.in_indonesia": "Posisi Anda",
  "tree.permit_expiry": "Jendela izin tinggal",
  "tree.holds_stay_permit": "Izin tinggal",
  "tree.current_status_code": "Status saat ini",
  "tree.stay_permit_code": "Kode izin",
  "tree.renewal_paid": "Pembayaran perpanjangan",
  "tree.overstay_days": "Overstay aktif",
  "tree.wants_onshore_conversion": "Niat konversi",
  "tree.application_channel": "Kanal permohonan",
  "tree.nationalities": "Paspor",
  "tree.birth_date": "Pemeriksaan usia",
  "tree.category": "Kategori",
  "tree.trip_scope": "Tujuan perjalanan",
  "tree.entry_pattern": "Pola masuk",
  "tree.sponsor_category": "Kategori sponsor",
  "tree.business_activity": "Kegiatan bisnis",
  "tree.business_sponsor_confirmed": "Sponsor perusahaan",
  "tree.work_payer": "Siapa yang menggaji",
  "tree.work_indonesia_compensation": "Sumber pembayaran",
  "tree.work_sponsor_confirmed": "Sponsor kerja",
  "tree.sponsor_government_invitation": "Undangan pemerintah",
  "tree.sponsor_government_collaboration": "Kolaborasi pemerintah",
  "tree.sponsor_world_figure_invitation": "Undangan tokoh dunia",
  "tree.sponsor_diplomatic_household": "Rumah tangga diplomat",
  "tree.sponsor_trade_office": "Penjamin kantor dagang",
  "tree.remote_clients": "Lokasi klien",
  "tree.remote_compensation": "Sumber pembayaran",
  "tree.remote_employer_country": "Negara pemberi kerja",
  "tree.remote_pt_pma": "Kaitan PT PMA",
  "tree.stay_days": "Lama tinggal",
  "tree.investment_vehicle": "Dasar investasi",
  "tree.investment_pt_pma": "Komitmen PT PMA",
  "tree.investment_capital_idr": "Modal investasi",
  "tree.investment_paid_up_capital_idr": "Modal disetor",
  "tree.investment_role": "Peran perusahaan",
  "tree.investment_establishes_company": "Perusahaan di Indonesia",
  "tree.investment_foreign_branch": "Cabang atau anak perusahaan asing",
  "tree.investment_ikn_subsidiary": "Kantor cabang atau anak perusahaan di IKN",
  "tree.investment_capital_market_only": "Hanya pasar modal",
  "tree.investment_meets_threshold": "Batas minimum terpublikasi",
  "tree.family_relation": "Hubungan keluarga",
  "tree.marital_status": "Status perkawinan",
  "tree.family_sponsor_nationalities": "Paspor sponsor",
  "tree.family_sponsor_status_code": "Status sponsor",
  "tree.family_sponsor_permit_basis": "Dasar izin sponsor",
  "tree.family_marriage_registered": "Catatan pernikahan",
  "tree.family_stepchild_marriage_certificate_confirmed":
    "Akta nikah orang tua",
  "tree.family_stepchild_birth_certificate_confirmed": "Akta lahir",
  "tree.family_sponsor_confirmed": "Sponsor keluarga",
  "tree.retirement_penjamin_confirmed": "Penjamin pensiun",
  "tree.retirement_basis": "Dasar tinggal panjang",
  "tree.secondhome_basis": "Dasar Second Home",
  "tree.secondhome_deposit_usd": "Deposito bank",
  "tree.secondhome_state_bank": "Jenis bank",
  "tree.secondhome_own_name": "Pemilik rekening",
  "tree.secondhome_property_value_usd": "Nilai properti",
  "tree.secondhome_passive_income_usd": "Penghasilan atau tunjangan",
  "tree.study_level": "Tingkat studi",
  "tree.study_admission_confirmed": "Penerimaan",
  "tree.study_sponsor_confirmed": "Sponsor studi",
  "tree.diaspora_connection": "Konteks diaspora",
  "tree.diaspora_documents": "Bukti hubungan",
  "tree.other_purpose": "Konteks kegiatan",
  "tree.other_paid_activity": "Kegiatan berbayar",
  "tree.review_gate": "Pemeriksaan keamanan",
  "tree.confirmation": "Jawaban Anda",
  "tree.verdict": "Hasil",
  "tree.sr_path_label": "Jalur Anda sejauh ini",
  "tree.sr_status.done": "sudah dijawab",
  "tree.sr_status.current": "langkah saat ini",
  "tree.sr_status.pending": "belum tercapai",
  "tree.sr_status.pruned": "cabang wawancara berbeda",

  "paths.counter.label": "{{count}} cabang wawancara",
  "paths.counter.aria": "{{count}} cabang wawancara tersisa",

  "confirmation.title": "Berikut yang Anda sampaikan",
  "confirmation.your_answers": "Jawaban Anda",
  "confirmation.group.location": "Situasi saat ini",
  "confirmation.group.identity": "Tentang Anda",
  "confirmation.group.intent": "Tujuan Anda",
  "confirmation.group.details": "Detail rencana Anda",
  "confirmation.group.review": "Sinyal tinjauan",
  "confirmation.assumptions_title": "Asumsi yang kami buat",
  "confirmation.edit": "Ubah",
  "confirmation.paths_remaining": "{{count}} cabang wawancara tersisa",
  "confirmation.price_preview":
    "Jika layanan Bali Zero yang didukung memiliki harga terverifikasi, harganya akan tampil sebagai satu jumlah all-inclusive.",
  "confirmation.cta": "Lihat opsi saya",

  "verdict.headline.SUPPORTED_CANDIDATES": "Ada jalan ke depan.",
  "verdict.headline.HUMAN_REVIEW_REQUIRED":
    "Beberapa hal perlu diperiksa lebih lanjut",
  "verdict.headline.NO_SUPPORTED_PATH":
    "Jalur persis ini belum didukung — ini alternatifnya",
  "verdict.headline.NO_SUPPORTED_PATH_NO_DOOR":
    "Alat ini tidak dapat memastikan jalur tersebut",
  "verdict.headline.TEMPORARILY_UNAVAILABLE": "Jeda sejenak dalam perjalanan.",
  "verdict.headline.NEEDS_INPUT": "Sedikit lagi",
  "verdict.headline.SECOND_HOME_STUDIO":
    "Di bawah ambang batas jaminan Second Home",
  "verdict.evaluating": "Memeriksa opsi Anda…",
  "verdict.eligibility.eligible": "Memenuhi syarat",
  "verdict.eligibility.likely": "Kemungkinan besar",
  "verdict.eligibility.conditional": "Bersyarat",
  "verdict.eligibility.likely-not": "Kemungkinan tidak",
  "verdict.state_description.SUPPORTED_CANDIDATES":
    "Opsi-opsi ini sesuai dengan jawaban yang Anda berikan.",
  "verdict.state_description.HUMAN_REVIEW_REQUIRED":
    "Lihat hal yang perlu diperiksa di bawah ini. Anda dapat meminta bantuan konsultan Bali Zero.",
  "verdict.state_description.NO_SUPPORTED_PATH":
    "Kami tidak akan memaksakan jalur yang tidak cocok — inilah yang dibuka oleh jawaban Anda.",
  "verdict.state_description.NO_SUPPORTED_PATH_NO_DOOR":
    "Rincian di bawah menjelaskan mengapa belum ada visa yang cocok. Gunakan rincian itu untuk memeriksa jawaban Anda atau mempersiapkan konsultasi.",
  "verdict.state_description.TEMPORARILY_UNAVAILABLE":
    "Kami belum bisa memeriksa opsi Anda saat ini. Jawaban Anda masih ada di halaman ini.",
  "verdict.state_description.NEEDS_INPUT":
    "Selesaikan wawancara untuk melihat opsi Anda.",
  "verdict.state_description.SECOND_HOME_STUDIO":
    "Angka jaminan yang Anda nyatakan belum mencapai ambang batas Rumah Kedua (E33). Alasannya, dan tempat memeriksa jalur lainnya, ada tepat di bawah.",
  "verdict.provenance_headline.CLIENT_GUARD": "Hasil belum dapat kami pastikan",
  "verdict.provenance_headline.NETWORK_FAILURE":
    "Layanan keputusan tidak dapat dihubungi",
  "verdict.provenance_headline.SHADOW":
    "Verifikasi penilaian sedang berlangsung",
  "verdict.provenance_headline.PREVIEW":
    "Hanya pratinjau — bukan keputusan langsung",
  "verdict.provenance_description.CLIENT_GUARD":
    "Periksa keterangan di bawah ini. Anda dapat meninjau jawaban atau meminta bantuan konsultan.",
  "verdict.provenance_description.NETWORK_FAILURE":
    "Tidak ada hasil yang dibuat. Jawaban Anda tidak diganti dengan tebakan.",
  "verdict.provenance_description.SHADOW":
    "Penilaian Anda dicatat untuk verifikasi; tidak ada jalur visa yang ditampilkan dalam mode ini.",
  "verdict.provenance_description.PREVIEW":
    "Layar ini memakai data uji untuk peninjauan produk dan tidak dapat mendukung rekomendasi.",

  "outcome.timeline_title": "Linimasa",
  "outcome.timeline_pending":
    "Bali Zero belum memiliki kepastian lama proses untuk visa ini. Konsultan Bali Zero dapat membantu Anda memeriksa perkiraan terbaru sebelum Anda memesan perjalanan.",
  "outcome.path_counter": "Jalur {{index}} dari {{total}}",
  "outcome.jump_to": "Lihat {{code}}",
  "outcome.back_to_paths": "Kembali ke pilihan visa",
  "outcome.b1_method": "Bagaimana Anda akan mengajukan B1?",
  "outcome.b1_online": "Daring",
  "outcome.b1_arrival": "Saat kedatangan",
  "outcome.visit_length": "Anda berencana tinggal {{days}} hari.",
  "outcome.short_comparison":
    "Dengan kewarganegaraan Anda, B1 bisa diperoleh saat kedatangan untuk 30 hari dan diperpanjang sekali. C1 memberi izin tinggal awal 60 hari. Ajukan C1 secara daring sebelum berangkat dengan rekening koran tiga bulan terakhir yang menunjukkan saldo minimal USD 2.000 atau setara.",
  "outcome.checked": "Dokumen {{code}} yang ditandai: {{done}} dari {{total}}",
  "outcome.checked_on": "Diperiksa pada {{date}} berdasarkan sumber di atas.",
  "outcome.checked_on_plain": "Diperiksa pada {{date}}.",
  "outcome.price_label": "Harga all-inclusive",
  "outcome.visa_application_price": "Harga pengajuan visa",
  "outcome.price_all_inclusive":
    "Sudah termasuk biaya pemerintah dan jasa Bali Zero.",
  "outcome.duration_years": "Izin tinggal {{count}} tahun",
  "outcome.duration_days": "Izin tinggal {{count}} hari",
  "outcome.duration_quote": "Minta penawaran untuk {{label}}",
  "outcome.duration_alternative": "Pilihan lain: {{label}} — {{price}}",
  "outcome.duration_extension":
    "Rencana tinggal Anda lebih lama dari izin terpanjang di sini — tanyakan perpanjangan kepada konsultan Anda sebelum izin berakhir.",
  "outcome.stay_permit_renewal.365_5":
    "Izin tinggal ini dapat diperpanjang hingga 5 kali, masing-masing 1 tahun.",
  "outcome.stay_permit_renewal.d12":
    "Setiap kedatangan mengizinkan Anda tinggal hingga 180 hari. Jika Imigrasi menyetujui satu kali perpanjangan hingga 180 hari lagi, Anda dapat tinggal hingga 360 hari berturut-turut. Sponsor dapat mengajukan perpanjangan izin tinggal secara daring melalui akun eVisa yang telah terdaftar. Masa berlaku visa satu atau dua tahun terpisah dari batas izin tinggal Anda. Izin tinggal kunjungan ini tidak dapat dialihkan menjadi izin tinggal terbatas (ITAS).",
  "outcome.stay_permit_renewal.60_2":
    "Masa tinggal ini dapat diperpanjang hingga 2 kali, masing-masing 60 hari, dengan total maksimal 180 hari.",
  "outcome.stay_permit_renewal.per_entry_60_2":
    "Setiap kedatangan memberi izin tinggal 60 hari, dapat diperpanjang hingga 2 kali, masing-masing 60 hari.",
  "outcome.stay_permit_longer_stay.verified":
    "Untuk tinggal lebih lama, Anda dapat mengajukan perpanjangan. Imigrasi menentukan apakah permohonan disetujui.",
  "outcome.stay_permit_longer_stay.unknown":
    "Rencana Anda melebihi masa tinggal awal. Periksa pilihan Anda sebelum bepergian.",
  "outcome.duration_label_years": "{{count}} tahun",
  "outcome.duration_label_days": "{{count}} hari",
  "outcome.price_valid_until": "Penawaran berlaku hingga {{date}}",
  "outcome.price_free": "Gratis",
  "outcome.whatsapp_summary_header": "Ringkasan keputusan Visa Oracle:",
  "outcome.c12_extension_title": "Memperpanjang izin tinggal C12",
  "outcome.c12_extension_180":
    "Jika izin tinggal awal Anda 180 hari, penjamin dapat mengajukan perpanjangan selama 180 hari lagi. Perpanjangan memerlukan persetujuan Imigrasi. Total masa tinggal paling lama 12 bulan sejak kedatangan.",
  "outcome.c12_extension_60":
    "Jika izin tinggal awal Anda 60 hari, konfirmasikan jangka waktu perpanjangan kepada Imigrasi sebelum merencanakan tinggal lebih lama.",
  "outcome.c12_extension_source": "Lihat tabel perpanjangan Imigrasi Palembang",
  "outcome.checklist_title": "Dokumen yang perlu Anda siapkan",
  "outcome.prohibited_title": "Yang tidak diperbolehkan dengan izin ini",
  "outcome.next_steps_title": "Langkah berikutnya",
  "d12_visit.title": "Sedang mempertimbangkan kunjungan prainvestasi?",
  "d12_visit.scope":
    "Informasi umum untuk kunjungan prainvestasi terpisah. D12 digunakan untuk survei atau studi kelayakan. Setiap kedatangan mengizinkan masa tinggal awal hingga 180 hari. Jika Imigrasi menyetujui satu kali perpanjangan hingga 180 hari, masa tinggal dapat mencapai 360 hari. D12 tidak mengizinkan Anda bekerja dan tidak dapat dialihkan langsung menjadi izin tinggal terbatas (ITAS).",
  "d12_visit.over_max":
    "Satu masa tinggal D12 tidak dapat mencakup seluruh durasi yang Anda minta. D12 bukan jalur yang memenuhi syarat untuk masa tinggal berkelanjutan di atas 360 hari.",
  "d12_visit.link": "Lihat persyaratan D12 di situs Imigrasi Indonesia",
  "d12_visit.reassess":
    "Periksa kembali perjalanan saya sebagai kunjungan bisnis",
  "outcome.whatsapp_cta": "Lanjutkan di WhatsApp",
  "outcome.qr_aria":
    "Kode QR — pindai untuk melanjutkan ringkasan ini di WhatsApp lewat ponsel Anda",
  "outcome.print_cta": "Cetak / simpan sebagai PDF",
  "outcome.copy_cta": "Salin ringkasan",
  "outcome.copy_confirmed": "Disalin ke papan klip",
  "outcome.copy_failed": "Gagal menyalin — coba pilih teksnya secara manual",
  "outcome.share_title": "Ringkasan keputusan Visa Oracle",
  "outcome.share_cta": "Bagikan ringkasan",
  "outcome.share_confirmed": "Dibagikan",
  "outcome.decision_reference": "Referensi keputusan: {{id}}",
  "outcome.supported_paths": "Jalur yang didukung",
  "outcome.b1_c1_comparison":
    "Kewarganegaraan Anda memungkinkan B1 saat kedatangan selama 30 hari, dengan satu kali perpanjangan. Kunjungan Anda{{duration}} juga sesuai dengan C1, dengan izin tinggal awal hingga 60 hari yang dapat diperpanjang hingga total 180 hari. Ajukan C1 secara daring sebelum berangkat dengan rekening koran tiga bulan terakhir yang menunjukkan saldo minimal USD 2.000 atau setara.",
  "outcome.visit_duration": " ({{days}} hari)",
  "outcome.rank": "Peringkat {{rank}}",
  "outcome.axis.legal": "Kelayakan hukum",
  "outcome.axis.operational": "Ketersediaan saat ini",
  "outcome.axis.service": "Layanan Bali Zero",
  "outcome.status.SUPPORTED": "Didukung",
  "outcome.status.CONDITIONAL": "Bersyarat",
  "outcome.status.NOT_SUPPORTED": "Tidak didukung",
  "outcome.status.UNKNOWN": "Belum diketahui",
  "outcome.status.AVAILABLE": "Tersedia",
  "outcome.status.TEMPORARILY_UNAVAILABLE": "Sementara tidak tersedia",
  "outcome.status.CONTACT_REQUIRED": "Perlu menghubungi kami",
  "outcome.status.NOT_OFFERED": "Tidak ditawarkan",
  "outcome.why_supported": "Mengapa jalur ini didukung",
  "outcome.timeline_none":
    "Tidak ada visa yang perlu diproses sebelumnya — izin masuk diberikan di perbatasan.",
  "outcome.timeline_within_one": "Biasanya dalam 1 hari kerja",
  "outcome.timeline_typical_exact": "Biasanya {{days}} hari kerja",
  "outcome.timeline_typical_range": "Biasanya {{min}}–{{max}} hari kerja",
  "outcome.share_timing_indicative": "{{typical}} (perkiraan)",
  "outcome.timeline_if_today":
    "Jika dokumen Anda lengkap hari ini: sekitar {{from}} – {{to}}.",
  "outcome.timeline_if_today_single":
    "Jika dokumen Anda lengkap hari ini: sekitar {{date}}.",
  "outcome.timeline_indicative":
    "Perkiraan waktu proses Bali Zero dalam hari kerja Indonesia, dihitung sejak dokumen lengkap. Ditjen Imigrasi menentukan waktu proses sebenarnya. Periksa perkiraan terbaru sebelum memesan perjalanan.",
  "outcome.document_status.CONDITIONAL": "Bersyarat",
  "outcome.document_status.UNKNOWN": "Perlu dikonfirmasi",
  "q.sponsor_category.work":
    "Siapa yang akan menjadi penjamin untuk pekerjaan Anda di Indonesia?",
  "q.sponsor_category.work.hint":
    "Pilih orang atau lembaga yang akan menjadi penjamin untuk pekerjaan Anda.",
  "verdict.headline.LOCAL_PAY": "Mari periksa pilihan visa kerja Anda",
  "verdict.state_description.LOCAL_PAY":
    "Anda menyebutkan bahwa perorangan atau perusahaan di Indonesia akan membayar Anda atas pekerjaan tersebut. Untuk menilainya, kami perlu mengetahui beberapa hal tentang pekerjaan Anda.",
  "outcome.needs_input_body": "Beberapa detail masih kurang:",
  "outcome.next_detail": "Mari kita periksa satu hal dulu.",
  "outcome.answer_missing_input": "Jawab ini",
  "outcome.retryable": "Anda dapat mencoba evaluasi ini kembali dengan aman.",
  "outcome.not_retryable":
    "Periksa perinciannya di bawah ini sebelum melanjutkan. Anda dapat meminta bantuan konsultan Bali Zero.",
  "outcome.sources_title": "Sumber yang digunakan untuk keputusan ini",
  "outcome.source_page": "Halaman visa",
  "outcome.source_catalog": "Entri katalog visa",
  "outcome.source_context": "Referensi terkait",
  "outcome.source_unavailable":
    "Halaman tidak tersedia saat diperiksa pada 29 Desember 2026.",
  "outcome.source_show_dates": "Tampilkan tanggal sumber",
  "outcome.source_hide_dates": "Sembunyikan tanggal sumber",
  "outcome.source_dates":
    "Catatan sumber sejak {{effective}} · terakhir diperiksa {{observed}} (UTC)",
  "outcome.source_archive_dates":
    "Catatan sumber sejak {{effective}} · Catatan diperiksa pada {{observed}} (UTC)",
  "outcome.source_record.CURRENT": "Catatan asli",
  "outcome.source_record.UNKNOWN": "Kemutakhiran catatan asli tidak diketahui",
  "outcome.source_record.STALE": "Periksa kembali catatan asli.",
  "outcome.source_register": "BPK · {{document}} · berlaku mulai {{from}}",
  "outcome.freshness.CURRENT": "Terkini",
  "outcome.freshness.STALE": "Sumber ini perlu diperiksa kembali.",
  "outcome.freshness.UNKNOWN": "Status pemeriksaan tidak diketahui",
  "outcome.provenance.CLIENT_GUARD.title": "Perlu pemeriksaan lebih lanjut",
  "outcome.provenance.CLIENT_GUARD.body":
    "Kami belum dapat menampilkan pilihan visa sebelum informasi ini terverifikasi.",
  "outcome.provenance.NETWORK_FAILURE.title":
    "Layanan keputusan tidak tersedia",
  "outcome.provenance.NETWORK_FAILURE.body":
    "Layanan keputusan tidak dapat dihubungi. Tidak ada yang ditebak — silakan coba lagi dalam beberapa menit.",
  "outcome.provenance.SHADOW.title": "Mode verifikasi",
  "outcome.provenance.SHADOW.body":
    "Penilaian ini dicatat untuk verifikasi; tidak ada jalur visa yang ditampilkan dalam mode ini.",
  "outcome.provenance.PREVIEW.title": "Data pratinjau",
  "outcome.provenance.PREVIEW.body":
    "Konten ini hanya untuk pengujian dan bukan rekomendasi.",
  "outcome.assumptions_receipt_title": "Yang kami asumsikan",
  "outcome.assumptions_receipt_empty":
    "Tidak ada asumsi yang diperlukan — semua jawaban diberikan langsung.",
  "outcome.freshness_stamp": "Diperiksa berdasarkan aturan pada {{date}}",
  "outcome.disclaimer.not_government":
    "Ini alat bantu keputusan privat, bukan layanan pemerintah.",
  "outcome.disclaimer.based_on_facts":
    "Hasil ini hanya mencerminkan data yang Anda masukkan dan sumber bertanggal yang ditampilkan di atas.",
  "outcome.disclaimer.not_approval":
    "Ini bukan persetujuan, jaminan, atau pengajuan resmi.",
  "outcome.disclaimer.complex_to_human":
    "Jika Anda mengungkapkan catatan kriminal atau memberikan jawaban yang tidak dapat dinilai dengan aturan ini, mintalah saran sebelum memilih jalur visa. Keterangan lain yang Anda ungkapkan muncul sebagai syarat yang perlu diperiksa sebelum mengajukan permohonan. Keputusan akhir berada di tangan Ditjen Imigrasi.",
  // Never "penahanan" (detention) for a decision hold: this is immigration copy.
  "outcome.disclaimer.second_home_studio":
    "Hasil ini berkaitan dengan angka jaminan yang Anda nyatakan, yang masih di bawah ambang batas Rumah Kedua (E33) — Second Home Studio menampilkan jalur-jalur dan angka untuk kasus Anda.",
  "outcome.alternatives_title": "Pintu yang terbuka",
  "outcome.alternatives_intro":
    "Jalur lain yang dapat dipastikan alat ini untuk Anda.",
  "outcome.no_path_body":
    "Kombinasi yang Anda jelaskan tidak cocok dengan jalur visa mana pun yang dapat dipastikan alat ini.",
  "outcome.temporarily_unavailable_body":
    "Pemeriksaan tidak dapat dijalankan saat ini. Silakan coba lagi dalam beberapa menit.",
  "outcome.human_review_body":
    "Beberapa hal perlu ditinjau lebih lanjut. Anda dapat membahasnya dengan konsultan Bali Zero.",
  "outcome.conditions.title": "Sebelum Anda mengajukan",
  "outcome.conditions.intro":
    "Periksa hal-hal berikut sebelum mengajukan permohonan. Konsultan Bali Zero dapat membantu.",
  "outcome.review_group_case.title":
    "Hal yang dapat Anda bahas dengan konsultan Bali Zero",
  "outcome.review_group_system.title":
    "Pemeriksaan di pihak kami, bukan pada jawaban Anda",
  "outcome.review.element.rule": "Mengapa hasil ini ditunda",
  "outcome.review.element.checked": "Apa yang diperiksa peninjau",
  "outcome.review.element.prepare": "Apa yang perlu disiapkan",
  "outcome.review.element.handling": "Bagaimana hal ini ditangani",
  "outcome.review_cause_unsure":
    "Anda menjawab “Tidak yakin” pada: {{question}}",
  "outcome.review_cause_answer":
    "Anda menjawab “{{answer}}” pada: {{question}}",
  "outcome.review_cause_edit_aria": "Ubah jawaban Anda pada: {{question}}",
  "outcome.overstay_reassurance":
    "Overstay bisa diselesaikan. Ini bukan akhir cerita Anda di sini.",
  "outcome.second_home_studio_link": "Buka Second Home Studio",

  "prototype.badge": "Dukungan keputusan visa",
  "prototype.badge.detail":
    "Hanya jalur yang dapat dipastikan alat ini yang tampil sebagai jalur yang didukung.",

  "theme.toggle.aria": "Ganti antara mode terang dan gelap",
  "theme.toggle.light": "Terang",
  "theme.toggle.dark": "Gelap",
  "language.toggle.aria": "Ganti bahasa",
  "language.option.en": "EN",
  "language.option.id": "ID",
  "language.option.en.aria": "EN, ganti ke bahasa Inggris",
  "language.option.id.aria": "ID, ganti ke Bahasa Indonesia",

  "footer.disclaimer":
    "Visa Oracle adalah alat bantu keputusan privat. Ini bukan layanan pemerintah, persetujuan, atau pengajuan. Ditjen Imigrasi yang memutuskan. Melihat hasil ini tidak otomatis membuat permintaan konsultasi.",
  "footer.privacy": "Kebijakan privasi Visa Oracle",
  "tree.investment_currency": "Mata uang investasi",
  "tree.investment_amount_usd": "Jumlah investasi",
  "tree.retirement_undecided_basis": "Jalur tinggal panjang",

  "outcome.why_fits": "Mengapa ini cocok",
  "outcome.reason_generic":
    "Penilaian mendukung opsi ini untuk jawaban yang Anda berikan.",
  "outcome.legal_references": "Dasar hukum",
  "outcome.reason_generic_no_path":
    "Jalur ini tidak didukung untuk jawaban yang Anda berikan.",
};

export const dict = { en, id };

/** Finding #16 (adversarial review 2026-07-17): design doc §3's ID register
 * rule is "body-first, warm-formal" — Indonesian readers of this register
 * expect the explanatory sentence before the terse headline, the reverse
 * of the EN "headline, then body" convention this route was built with
 * throughout. Consumers that render a heading+body pair (VerdictReveal)
 * read this flag to swap the render order per language rather than
 * hardcoding the EN ordering everywhere. */
export const BODY_FIRST: Record<Language, boolean> = { en: false, id: true };

/** Matches `{{plural:singular|plural}}` markers — see `translate()` below.
 * Kept as a plain literal-string marker (not a `{{count}}`-style var) so an
 * English string can carry the ONE irregular plural it needs ("branch" →
 * "branches") without a second interpolation pass at every call site. */
const PLURAL_MARKER_RE = /\{\{plural:([^|{}]*)\|([^{}]*)\}\}/g;

/** Simple `{{var}}` interpolation, plus one narrow pluralization escape
 * hatch: `{{plural:singular|plural}}` resolves to `singular` when
 * `vars.count === 1`, else `plural` — still not full ICU pluralization
 * (this file does not need that at its current scale), just enough to stop
 * "1 interview branches" reading as a typo. Bahasa Indonesia does not
 * inflect nouns for number, so ID strings simply never use the marker.
 * Missing keys return the raw key (visibly broken, never silent). */
export function translate(
  language: Language,
  key: Keys,
  vars?: Record<string, string | number>,
): string {
  const table = dict[language];
  let value: string = table[key] ?? key;
  if (vars) {
    for (const [name, v] of Object.entries(vars)) {
      value = value.replaceAll(`{{${name}}}`, String(v));
    }
    if (typeof vars.count === "number") {
      const count = vars.count;
      value = value.replace(
        PLURAL_MARKER_RE,
        (_match, singular: string, plural: string) =>
          count === 1 ? singular : plural,
      );
    }
  }
  return value;
}

export type { Keys as I18nKey };
