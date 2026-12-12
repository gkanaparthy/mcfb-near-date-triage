# Sample data

Prepared by the Montgomery County Food Bank (MCFB) for the Impact Lab. Each problem brief in [`problems/`](../problems/) lists the files it uses.

**Everything in these files is invented.** No real partner agency, store, donor or neighbor appears. The columns, categories, statuses and timings follow what MCFB's Claude Corps fellows saw and were told during discovery (Nov to Dec 2026). Figures are approximate and made up.

## The four problems

1. Getting food that's close to its date to the right place while it's still good.
2. Knowing which donors to call next.
3. Making it easier for partner agencies to order.
4. Putting AI to work on sensitive records, responsibly (A: monthly partner reports; B: mailed checks).

## Make it plug in

- Start from an export that exists; there is no live feed from the warehouse (Primarius) or donor (Raiser's Edge) systems.
- Hand back something usable on Monday: a spreadsheet, an email draft, a printed sheet, a file another system accepts.
- Acknowledge the constraints: every problem comes with hard limits MCFB set, listed in its brief. You can't build just anything. For example, nothing writes into Primarius, Raiser's Edge, Airtable or Link2Feed.
- A person approves anything that reaches a partner, donor or neighbor.
- Most office staff have Claude; warehouse staff and drivers don't.
- Work on IDs and totals, not names. Records about neighbors stay out entirely.
- A tool counts as done at MCFB only when a named staff member owns it.
- Show input and output: demo on these files, with what went in, what came out, and what a person still decides.

## What can go into Claude, and what stays out

Where MCFB draws the line today. It matters most for problems 2 and 4.

Can go in:

- Public information and MCFB's published reports.
- Operations data with no personal details: inventory, pounds, order totals, schedules.
- Partner agency business records, by partner ID.
- Totals and de-identified records, where a random code stands in for each person.

Stays out:

- Anything that identifies a neighbor or a household: intake records, route lists, rosters.
- Anything from benefits applications, and any health information.
- Check images, bank and card numbers, Social Security and ID numbers.
- Donor names, addresses and contact details. Work on donor IDs and giving patterns.

The names in the sample donor and check files are invented so you can test matching. MCFB is still setting its rules for real donor data in AI.

## Files

### Problem 1

**shared_partners.csv** (95 rows). 95 invented partner agencies. Types, sizes and habits follow MCFB's real mix; no real partner is in here.

- `partner_id`: Stable ID used in every other file.
- `label`: Display name. Real names are left out on purpose.
- `type`: Church pantry, community pantry, school pantry, senior housing site, shelter, meal site or mobile market host.
- `zip`: ZIP code of the site.
- `town`
- `orders_placed_by`: Who places its orders: the partner on the portal, a school counselor, or MCFB Programs staff.
- `gets_food_by`: Delivery by MCFB truck, or pickup at MCFB's dock.
- `usual_order_days`: Days it usually orders.
- `distribution_days`: Days it hands out food.
- `families_per_week`: Rough families served a week.
- `has_cooler`: Refrigerated storage on site.
- `has_freezer`: Freezer on site.
- `cold_storage_pallets`: About how many pallets of cold food it can hold.
- `dry_storage_pallets`: About how many pallets of dry food it can hold.
- `pantry_software`: Link2Feed, other pantry software, or paper.
- `reports_monthly_by`: How its monthly numbers reach MCFB.
- `can_take_same_day_offer`: Invented: whether it could take an unplanned load today. Blank means nobody knows, which is the real situation.

**shared_distribution_calendar.csv** (437 rows). Every partner distribution from Fri, Dec 11 to Thu, Dec 31, in the shape of MCFB's Airtable schedule.

- `date`: Distribution date.
- `weekday`
- `partner_id`: Who is distributing.
- `distribution_type`: Pantry day, mobile market, school pantry day, senior box day or meal service.
- `zip`
- `start_time`: When the doors open.
- `food_drop_time`: Mobile markets only: when the truck drops pallets.
- `expected_households`: Households expected.
- `pallets_planned`: Mobile markets only: pallets dropped (8 to 10 is typical).
- `cancelled`: yes if cancelled.
- `cancel_reason`: Holiday, school break and so on.

**p1_inventory_on_hand.csv** (309 rows). 309 pallets in the warehouse at 6:30 AM on Fri, Dec 11, as a Primarius inventory export might show them.

- `pallet_id`: The pallet ID (PID) tag printed at receiving.
- `item_code`: Warehouse item code. M5500 to M3000 (mixed pallet to sorted box) is a real example of sorting into a new item.
- `item_description`: The short name partners see.
- `category`: Food category.
- `storage`: Dry, refrigerated or frozen.
- `source`: Retail rescue, Houston Food Bank, TEFAP / USDA, purchased, food drive, produce co-op or distribution-center surplus.
- `received_date`: Date it was received, or sorted into this item.
- `donation_date_on_record`: Original donation date. Sorted items keep the original date, which is why 'oldest first' can pick the wrong pallet.
- `sorted_on`: Date it was sorted into a new item, if it was.
- `date_on_label`: Best-by or use-by date when one was recorded. Often blank.
- `est_days_left`: Our estimate of days left, from the label or the category's typical shelf life. Not an MCFB rule.
- `est_basis`: Where the estimate came from.
- `cases_on_hand`: Cases on the pallet.
- `lbs`: Weight.
- `location`: Rack location (D dry, C cooler, F freezer) or DOCK if not put away yet.
- `posted_to_portal`: Whether partners can see and order it.
- `cases_on_open_orders`: Cases already promised to orders.

**p1_store_pickups_week.csv** (1,242 rows). A week of grocery-store pickups (Mon, Nov 30 to Sat, Dec 5): 70 invented stores, by category.

- `pickup_date`
- `weekday`
- `store_id`: Invented store ID.
- `chain`: Invented chain letter.
- `store_type`: Large grocery, discount grocery, supercenter, drugstore, warehouse club or bakery-cafe.
- `store_zip`
- `collected_by`: MCFB's retail truck, or a partner agency that collects directly.
- `category_as_entered`: Category as entered at MCFB.
- `pounds`: Pounds. 0 means the pickup was skipped.
- `how_it_reached_mcfb`: Driver's sheet, or a partner's email, text, call or paper slip (partner methods are illustrative).
- `entered_in_primarius_on`: When the pounds were logged.
- `days_late`: Days between pickup and logging. Partner pickups arrive late.
- `note`: Handwritten-style notes.
- `in_meal_connect`: Whether the pounds have been retyped into Houston Food Bank's system yet.

**p1_category_map_ILLUSTRATIVE.csv** (7 rows). How MCFB's categories might map to Houston Food Bank's. Illustrative only: the real match isn't written down.

- `category_as_entered`: MCFB category.
- `category_in_houston_system`: Category Houston's system expects (illustrative).
- `note`: Caveats.

### Problem 2

**p2_constituents.csv** (906 rows). 906 invented donors, households, businesses, foundations and groups, as a Raiser's Edge query might return them.

- `constituent_id`: Donor record ID. Use this, not names.
- `display_name`: Invented name (Texas plants and birds). No real donor is in here.
- `constituent_type`: Individual, household, business, foundation, or faith or civic group.
- `zip`: Home or business ZIP.
- `has_email`: Whether an email is on file (no addresses included).
- `has_phone`: Whether a phone is on file (no numbers included).
- `do_not_solicit`: yes means don't ask for money.
- `assigned_to`: Staff role who looks after this donor, if any.
- `first_gift_date`: First gift since Jan 2024.
- `first_gift_channel`: How the first gift came.
- `last_gift_date`: Most recent gift.
- `last_gift_amount`: Most recent gift amount (invented).
- `gift_count`: Gifts since Jan 2024.
- `lifetime_giving_since_2024`: Total since Jan 2024 (invented).
- `largest_gift`: Largest single gift.
- `gave_fy25`: Gave Jul 2024 to Jun 2025.
- `gave_fy26`: Gave Jul 2025 to Jun 2026.
- `gave_fy27_so_far`: Gave since Jul 1, 2026 (the current fiscal year).
- `monthly_status`: Monthly donors: active, ended by donor, or card failed.
- `monthly_amount`: Monthly gift.
- `giving_society_fy26`: Invented giving-society tier last year.
- `volunteer_hours_last_12_mo`: Hours volunteered.
- `events_attended`: Event codes from registrations.

**p2_gifts.csv** (3,021 rows). About 3,000 invented gifts, Jan 2024 to Tue, Dec 8, 2026.

- `gift_id`: Gift record ID.
- `constituent_id`: Who gave.
- `gift_date`: Date.
- `amount`: Amount (0 for in-kind).
- `payment_method`: Check, online card, recurring card, PayPal / Venmo, DAF grant, workplace giving, stock, in-kind.
- `appeal_code`: Which appeal it answered (see p2_appeals.csv).
- `fund`: General operating, a restricted program, or food-drive pounds.
- `gift_type`: One-time, recurring, sponsorship, grant, event registration or in-kind food drive (pounds in the text).
- `acknowledged`: Thanked yet?
- `acknowledged_on`: When.

**p2_appeals.csv** (30 rows). Invented appeal codes for three fiscal years. MCFB's fiscal year runs July to June.

- `appeal_code`: Code printed on reply slips and stored on each gift.
- `appeal_name`: What it was.
- `channel`: How it went out.
- `starts`: Start date.
- `fiscal_year`: Fiscal year.

**p2_contact_log.csv** (675 rows). Invented staff touches: cards, calls, meetings, tours.

- `date`: Date.
- `constituent_id`: Who.
- `staff_role`: Who reached out.
- `contact_type`: Card, email, call, meeting, tour, event conversation, failed-card follow-up.
- `outcome`: Short result.

### Problem 3
_Also uses shared_partners.csv, listed under problem 1._

**p3_available_food_list.csv** (55 rows). What the partner portal offers on Fri, Dec 11: the 'Available Food List'. Real listings have no photo and a blank description.

- `item_code`: Item code.
- `description`: Short name partners see.
- `category`: Category.
- `storage`: Dry, refrigerated or frozen.
- `packing`: Pack size text, as the portal shows it.
- `unit`: Ordered in cases.
- `weight_per_case_lb`: Pounds per case.
- `cases_available`: Cases left after open orders.
- `price_per_case`: 0.00 when there is no cost to the partner; invented shared-cost prices for purchased items.
- `no_cost_to_partner`: yes when the partner pays nothing for it.
- `limit_per_agency_cases`: Most cases one partner may order, if limited.
- `description_field`: Blank, as in the real portal.
- `photo`: Blank: no photos today.

**p3_orders.csv** (325 rows). 325 portal orders placed Mon, Nov 30 to Thu, Dec 10, with their status on Fri, Dec 11.

- `order_no`: Order number.
- `partner_id`: Who ordered.
- `placed_at`: When.
- `requested_date`: Delivery or pickup date asked for.
- `delivery_or_pickup`: Which.
- `time_partner_chose`: Time picked at checkout. About half pick 08:30; drivers don't use these times.
- `status`: Entered, Reviewed, Released, Picked, Confirmed (the portal's real steps).
- `comment_box`: Free text from checkout, often a request for something not listed.
- `lines`: Item lines.
- `total_cases_ordered`: Cases.
- `approx_lbs_ordered`: Approximate pounds.

**p3_order_lines.csv** (2,933 rows). Every line on those orders, with what happened to it.

- `order_no`: Order.
- `item_code`: Item.
- `description`: Short name.
- `storage`: Dry, refrigerated or frozen.
- `cases_ordered`: Cases asked for (blank for lines staff added from the comment box).
- `cases_released`: Cases kept when the warehouse processed the order, 48 hours out.
- `cases_picked`: Cases actually pulled.
- `line_result`: ok, reduced, removed, short at pick, added from the comment, or a produce placeholder.
- `removal_reason`: Why a line changed.
- `partner_told_before_truck`: Whether the partner heard before the truck. In reality: not known.

**p3_delivery_sheets.csv** (141 rows). The printed delivery sheets for Mon, Dec 7 to Fri, Dec 11, as data.

- `date`
- `driver`: Invented driver letter. One driver does only store pickups.
- `stop_type`: Delivery or store pickup.
- `who`: Partner or store.
- `order_no`
- `time_partner_chose`: Time picked at checkout.
- `window_given`: The two-hour window the driver actually works to.
- `pallets_dry`: Pallets to load.
- `pallets_refrigerated`: Pallets to load.
- `pallets_frozen`: Pallets to load.
- `stop_order`: Blank: the order of stops isn't written down today.
- `truck`: Blank: the sheet doesn't name the truck.
- `handwritten_note`: Changes written on the day.

**p3_partner_calls_ILLUSTRATIVE.csv** (132 rows). Invented partner calls and texts for two weeks. MCFB keeps no call log today, so the mix of reasons is our guess.

- `date`
- `time`
- `partner_id`
- `channel`
- `reason`: Why they called.
- `minutes`: How long.
- `handed_to`: Passed on to another team, if so.
- `resolved_same_day`: Fixed that day?

### Problem 4
_Track B matches checks against p2_constituents.csv, listed under problem 2. Answer keys are for testing and sit in [`answer-keys/`](answer-keys/): build first, then check._

**p4a_partner_reports_nov.csv** (90 rows). November's monthly partner reports, as they'd sit in Airtable. Some have mistakes planted on purpose.

- `report_id`: Report ID.
- `partner_id`: Who reported.
- `reporting_month`
- `fiscal_year`
- `report_kind`: Pantry, mobile market or school.
- `date_of_distribution`: Mobile markets: the market date.
- `source`: Airtable form, Airtable form filled by MCFB staff, or a Link2Feed export pasted in.
- `submitted_on`: Date entered. Due by Thu, Dec 3.
- `total_households`: Households served.
- `total_individuals`: People served (visits, not unique people).
- `age_0_17`: Ages 0 to 17.
- `age_18_64`: Ages 18 to 64.
- `age_65_plus`: 65 and over.
- `veterans`: Veterans.
- `eth_black`: Ethnicity counts (the five groups Houston asks for).
- `eth_hispanic`
- `eth_white`
- `eth_asian`
- `eth_other`
- `pct_food_from_mcfb`: Share of the pantry's food from MCFB.
- `meals_served`: Meal sites only.

**p4a_partner_reports_nov_by_zip.csv** (272 rows). People served by ZIP code for each form report. Link2Feed reports carry no ZIP codes here, as in real life.

- `report_id`: Report.
- `zip`: ZIP code.
- `people`: People from that ZIP.

**p4a_expected_reports_nov.csv** (92 rows). Who owed a report for November, built the way staff build their checklist.

- `partner_id`
- `report_kind`
- `distributions_expected_nov`: Distributions scheduled.
- `distributions_cancelled_nov`: Cancelled ones.
- `reports_due`: Reports owed.
- `on_link2feed`: MCFB pulls Link2Feed partners' numbers itself.

**p4a_visits_deidentified.csv** (11,874 rows). About 12,000 Link2Feed-style visits, Sep to Nov 2026, for 19 partners. No names: each person is a random key.

- `visit_id`: Visit.
- `visit_date`: Date.
- `person_key`: Random stand-in for Link2Feed's ID for a person. Blank for anonymous visits.
- `partner_id`: Where.
- `home_zip`: Home ZIP (sometimes blank).
- `household_size`: People in the household that day.
- `program`: TEFAP or pantry.
- `anonymous_visit`: yes when no person was recorded.

**answer-keys/p4a_ANSWER_KEY_seeded_issues.csv** (15 rows). The mistakes we planted in November's reports. Test against this after you build.

- `report_id`
- `partner_id`
- `issue`: What's wrong.
- `detail`: Specifics.

**p4b_check_scans.csv** (120 rows). 120 mailed checks from three deposit days, as fields a scanner might read. No images, no bank numbers.

- `scan_id`: Scan.
- `deposit_batch`: Deposit batch.
- `deposit_date`
- `check_number`: Check number.
- `check_date`: Date on the check.
- `amount_numeric`: Amount in numbers.
- `amount_written`: Amount in words, as read. They don't always agree.
- `payer_name_printed`: Name printed on the check (invented).
- `payer_zip`: ZIP from the printed address.
- `memo_line`: Memo.
- `reply_slip_present`: Whether the coded reply slip came back with it.
- `reply_slip_appeal_code`: Appeal code from the slip.
- `reply_slip_id_printed`: Donor ID printed on some slips.
- `reply_slip_barcode`: Barcode text on a few slips: donor ID and appeal.
- `reply_slip_handwritten`: Notes written on the slip.

**answer-keys/p4b_ANSWER_KEY_check_matches.csv** (120 rows). Which donor each check belongs to (or NEW), the appeal and the amount to record.

- `scan_id`
- `true_constituent_id`: Correct donor record, or NEW for someone not in the file.
- `appeal_code`: Appeal to record.
- `amount_to_record`: The written amount.
- `why_tricky`: What makes it hard.

**shared_zip_codes.csv** (21 rows). The 21 ZIP codes in MCFB's service area, with the town each mostly covers.

- `zip`: ZIP code.
- `town`: Main town (approximate).
- `in_mcfb_service_area`: Always yes here. 77339, 77328, 77358 and 77447 sit on some maps but are not MCFB's.

## If you need more

Generate it. Describe the fields and a few realistic examples to Claude and ask for as many records as you need. Keep it made-up: no real names, addresses, or donor details.
