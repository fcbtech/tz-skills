---
name: demo-account-setup
description: >
  Spin up a fresh Tranzact demo account end-to-end: signup, company onboarding, network counter-parties,
  master units, inventory items, costed BOMs (with optional routing and item images), and pre-canned
  transactions: Order Confirmations with invoices and challans, Purchase
  Orders with inwards and QIRs, and sales enquiries and quotations. Use this skill whenever the user
  wants to "create a demo account", "set up a new Tranzact demo", "make a fresh test company", "seed an
  account for a demo", "build a sandbox account for a customer demo", or any phrasing that implies
  provisioning a brand-new Tranzact account with pre-populated transactional data. Intended for
  non-technical teammates — it collects inputs conversationally, fills `data.md`, runs the bundled
  scripts in order in Claude's code-execution sandbox, and reports the credentials to share. The skill ONLY uses the
  standalone scripts shipped with it under `scripts/`. Do NOT use this skill to test arbitrary API
  endpoints or to catalog a curl.
---

# Demo Account Setup

Provision a fresh Tranzact demo account with realistic seed data, ready for a customer or internal
demo. Built for non-technical teammates: install the skill once in claude.ai → ask Claude to "set up
a demo account" → answer a handful of questions → done.

Everything runs inside Claude's code-execution sandbox. The sandbox already has Python 3.11+ and
`requests` available, so the teammate installs nothing on their machine.

The skill bundles the standalone Python scripts (`000_`–`013_`, plus the Phase-1 configuration steps
`014_set_inventory_entry_qir.py`, `015_configure_item_image.py` + `016_set_fg_images.py`, and the
Phase-1 masters step `017_seed_routing_masters.py`) plus a `data.md.template` under `scripts/`. They
are `stdlib + requests` only — no external framework imports.

## What the run produces

After a successful run the demo account will have:

1. A registered company with onboarding completed (billing address, delivery location, bank).
2. Three counter-parties on the network: a Supplier, a Buyer, and a "Both" company. Names come from
   `data.md` (`SUPPLIER_COMPANY_NAME`, `BUYER_COMPANY_NAME`, `BOTH_COMPANY_NAME`). Contact emails are
   derived as `<first_name>@<first_word_of_company>.test`.
3. Master units of measure seeded (derived from `[[BOM]]` rows in `data.md`).
4. Inventory items derived from `[[BOM]]` in `data.md` — every distinct item across all
   BOM nodes (finished goods, sub-assemblies, and bought leaves) is created on the account,
   deduped by name, at a per-unit price of `price / qty`. The item count is **not fixed** — it
   flexes with the good being modelled (a simple product seeds a handful of items; a richer
   multi-level one seeds more) — but is **hard-capped at 50 unique items**, a server-load ceiling
   `003` enforces (it aborts before creating anything if the tree exceeds 50). The top finished good
   is typed `"Sell"`; sub-assemblies and bought leaves are `"Both"`, so there are always ample
   sell-capable and buy-capable items for the downstream document steps. Each item carries its
   **HSN code** (from the BOM's `hsn`) and a positive **opening stock**, so invoices show HSNs and
   inventory doesn't start negative. When `batch_tracking` is on (default), each new item also gets
   an **opening-stock batch** — a barcode (= batch/lot number) with manufacturing + expiry dates and
   a rack (Info 1) / bin (Info 2), seeded on top of the opening stock — so the demo shows batches on
   opening inventory (and gives the sales steps a batch to exit). Enrichment only; never fails the run.
5. Three Order Confirmation flows (sales side). Each script picks its line items **at random**
   from the full sellable-goods catalog (no fixed offset), so the exact products vary per run
   while the catalog is exercised broadly across repeated runs. A little overlap between
   documents is acceptable for demo data:
   - OC for the first buyer (4 items).
   - OC for the second buyer (1 item), followed by a Challan and Invoice.
   - OC followed by an Invoice and two split Challans (3 items).

   When `batch_tracking` is on, finalizing an invoice **exits the sold batch**: if a sold good carries
   batches (e.g. the opening-stock batch from step 3), the oldest batch is drawn down to cover the sold
   quantity and recorded against the invoice — so the demo shows a finished good's batch leaving stock
   on sale. Enrichment only; a sold good with no batch is just a plain stock reduction.
6. Three Purchase Order flows (buy side). Each script picks its line items at random from the
   full buyable-goods catalog:
   - PO for the first supplier (3 items) → Inward (100%) → Invoice.
   - PO for the second supplier (3 items) → Inward (60% partial receipt).
   - PO for the first supplier (1 item) → split Inwards (40% + 60%) → two QIRs (full / 90% accept)
     → PRDC for the rejected 10% → Invoice for the full PO quantity. **The QIR step is a premium
     feature** (`grn-qir`); if it isn't enabled, this flow stops after the inwards (non-fatal — the
     PO + inwards are still created) and the run continues. **Each QIR/GRN is also batch-tracked:**
     every accepted raw-material item gets an auto-generated batch — a barcode (= batch/lot number)
     with manufacturing + expiry dates and a rack (Info 1) / bin (Info 2) — so the demo shows
     batch-tracked goods receipts. Controlled by `batch_tracking` in data.md (default on); batch
     tagging is enrichment only and never fails the run.
7. Three Sales Enquiries (lead-tracking side). **Sales Enquiry is a premium feature** (`ncd`); if it
   isn't enabled, this whole step is skipped (non-fatal) and the run continues.
   - SE for the first buyer (2 items).
   - SE for the second buyer (1 item), flipped to deal_status = Rejected.
   - SE for the first buyer (1 item) followed by an SQ-from-SE.
8. Three direct Sales Quotations:
   - SQ for the first buyer (2 items).
   - SQ for the second buyer (1 item), flipped to deal_status = Lost.
   - SQ for the first buyer (1 item), flipped to deal_status = Won.
9. Bills of Materials built from the `[[BOM]]` block(s) in `data.md` — a realistic **multi-level
   tree** by default (the top finished good, its manufactured sub-assemblies each with their own
   BOM, linked via `child_bom`, down to bought leaf materials), published bottom-up against the
   first non-reject store and the first available BOM number series. Each BOM can also carry
   **realistic costing** — optional `[BOM.charges]` (labour/machinery/electricity/other) and
   `[[BOM.scrap]]` byproduct rows — so a finished good's cost reflects rolled-up material + charges −
   scrap recovery (scrap byproducts are inventory items, seeded by `003` and counted in the item
   cap). The BOM step is **non-fatal**:
   if it fails for **any** reason (the `bom` premium feature
   not enabled → HTTP 426, or a backend error → HTTP 500), it is **skipped** and everything else is
   still created — the BOM can be added later by re-running `004` once the cause is resolved.
10. **(Optional)** The company logo, uploaded from the image file at `LOGO_PATH` — either one the
    teammate supplied, or one the agent fetched from the company website and saved during setup.
    If `LOGO_PATH` is empty the logo step is skipped (non-fatal) and the account has no logo.

The teammate gets a printable email + password to hand to the demo audience.

## Inputs to collect

All configurable inputs live in `scripts/data.md.template`. **Always ask the teammate for every
value** listed in the table below — do not silently auto-fill from the template. The template's
values are last-resort fallbacks used only when the teammate explicitly declines to supply a value
(e.g. "use default", "skip", "you pick"). Never invent values or pull constants from the `.py`
scripts.

**Exception:** `PASSWORD` is never asked. It is carried verbatim from `data.md.template` into
`data.md` — the demo password is not security-sensitive and not worth a prompt.

Group prompts into a small number of conversational asks (credentials, company profile, owner
contact, then the industry-driven block for counter-parties + inventory). Do not dump the full
table at once.

`BASE_URL` is **not** in the table below — it defaults to the value in `data.md.template` and is
**never asked about** in conversation. Always use that default as-is. **Only exception:** if the
teammate explicitly tells you to use a specific different base URL, use the one they give instead.
Carry the resulting value through to `data.md`. When — and only when — the teammate overrode it,
surface the base URL used in the final credentials report (Step 7); otherwise never show it.

| Key                     | Meaning                                | Default source            |
| ----------------------- | -------------------------------------- | ------------------------- |
| `EMAIL`                 | Login email for the new account        | ask — must be unique      |
| `PASSWORD`              | Login password (never asked)           | `data.md.template` (fixed)|
| `COMPANY_NAME`          | Demo company name                      | `data.md.template`        |
| `ADDRESS1`              | Office address line 1                  | `data.md.template`        |
| `PIN`                   | PIN code                               | `data.md.template`        |
| `CITY`                  | City                                   | `data.md.template`        |
| `STATE`                 | State                                  | `data.md.template`        |
| `COUNTRY`               | Country                                | `data.md.template`        |
| `FIRST_NAME`            | Owner first name                       | `data.md.template`        |
| `LAST_NAME`             | Owner last name                        | `data.md.template`        |
| `CONTACT_NO`            | Owner mobile (10 digits, no `+91`)     | `data.md.template`        |
| `SUPPLIER_COMPANY_NAME` | Counter-party (Supplier) name          | `data.md.template`        |
| `BUYER_COMPANY_NAME`    | Counter-party (Buyer) name             | `data.md.template`        |
| `BOTH_COMPANY_NAME`     | Counter-party (Both) name              | `data.md.template`        |
| `BOM`                   | Bill(s) of materials — sole source of inventory items + UoMs | `data.md.template` |
| `LOGO_PATH`             | Optional path to a logo image in the sandbox; empty ⇒ logo step skipped | `data.md.template` (empty) |

Always confirm `EMAIL` is unique on the target env — duplicate emails fail the signup.

## Procedure

The teammate's only actions are: (a) upload this skill in claude.ai → Customize → Skills → Add
skill, (b) start a chat and say "set up a demo account". Everything below runs inside the
code-execution sandbox.

### Step 1 — Locate the skill directory

The skill's files are mounted by the sandbox; resolve the directory containing this `SKILL.md` and
treat `scripts/` (sibling) as the working folder for all later commands.

### Step 2 — Load template defaults

Read `scripts/data.md.template`. Parse the TOML block to recover every default value. These defaults
are the **only** values shown to the user as suggestions. **Never** read or quote constants from the
`.py` scripts; the Python files are opaque executables from the user's perspective.

### Step 3 — Collect inputs conversationally

Ask the teammate for **every** key in the input table. Never auto-apply a template value without
first giving the teammate a chance to provide one. Group related fields into single prompts:

1. **Credentials** — `EMAIL` only (must be unique on the target env). Do not ask for `PASSWORD` —
   carry it verbatim from the template.
2. **Industry of the demo company.** Ask up front: *"What does the demo company do? (industry /
   line of business / what they buy and sell)"* — the answer drives the counter-party names,
   inventory items, and ideally the `COMPANY_NAME` too, so everything in the seeded account hangs
   together coherently.
3. **Company profile** — `COMPANY_NAME` (suggest an industry-flavoured name based on the answer
   above, e.g. *"Prime Window Works"* for a window manufacturer), `ADDRESS1`, `PIN`, `CITY`,
   `STATE`, `COUNTRY`.
4. **Owner contact** — `FIRST_NAME`, `LAST_NAME`, `CONTACT_NO` (10 digits, no `+91`).
5. **Counter-parties + inventory** (industry-derived, see below).
6. **Company logo (optional)** — `LOGO_PATH`. Ask whether the teammate wants a company logo on the
   account. Two ways to get one, both ending in a `LOGO_PATH` file that step 013 uploads:
   - **An image file** — the teammate gives the path to a png/jpg/webp in the sandbox (e.g. one
     they uploaded to the chat). Set `LOGO_PATH` to it.
   - **A company website** — if they have no file but can give the company's website URL, **you
     (the agent) fetch the logo from that site yourself** using your web/browser tools: find the
     brand logo, download it, save it to a file in the sandbox, and set `LOGO_PATH` to that file.
     (Do this during setup, before running 013 — the script only uploads whatever `LOGO_PATH`
     points at; it does not fetch anything itself.)
   If they decline or provide neither a file nor a reachable site, leave `LOGO_PATH` empty — the
   logo step is then skipped (non-fatal). Never generate or substitute a placeholder image.

For each value the teammate provides, replace the template default in memory. Only when the
teammate explicitly skips a field, fall back to the template default for that field.

**Industry-derived counter-parties + BOM(s).** Use the industry answer from prompt #2 to invent:

- Three plausible counter-party names — one Supplier, one Buyer, one "Both" — that would
  realistically transact with a company in that industry.
- A realistic **multi-level BOM tree** for the finished good(s) the company makes. Each `[[BOM]]`
  block is one node — a finished good or a sub-assembly — plus the parts it consumes. The BOMs are
  the **sole source of truth** for the inventory items and UoMs seeded on the account (there is no
  separate `INVENTORY_ITEMS` list). How many blocks, how many items, and how deep the tree goes
  all **flex with the good** — see "Author the BOM tree" below for the method. This is the default;
  a flat single-level seed is available as a quick alternative.

`[[BOM]]` shape (TOML):

```toml
[[BOM]]
[BOM.FG]                 # the node's finished good (exactly one per block). "Sell" if it's the
qty = 1                  # top good, "Both" if it's a sub-assembly (an FG that is also consumed).
unit = "Pcs"
name = "Sliding Window"
price = 8500             # value of `qty` units of the FG (per-unit = price / qty)
type = "Sell"

[[BOM.RM]]               # one or more parts this node consumes (bought leaves are "Both")
qty = 12
unit = "Sqft"
name = "Float Glass"
price = 960
type = "Both"
# child_bom = true        # set on a part that is itself MANUFACTURED: links it to its own
                          # BOM so its sub-parts expand inline (this is what nests the tree).
                          # The part must be the [BOM.FG] of an EARLIER [[BOM]] block (published
                          # first). Pass a bom_number/bom_name string to target a specific BOM.

# ...more [[BOM.RM]] rows as needed
```

**Author the BOM tree.** Real goods are made as a *tree*, not a flat list: a finished good is
built from parts, some of which the company **makes** itself (sub-assemblies, each with its own
BOM) and some it **buys** finished (leaf materials).

**Every good's tree is unique — derive it from how *that* good is actually made; never reshape a
good to match an example.** The number of BOMs, the number of items, how deep it nests, and *where*
it nests all fall out of the specific product. A garam-masala pack, a cotton shirt, an LED bulb, a
sofa and a table fan decompose into completely different shapes — different depths, different
breadths, a different branch carrying the depth, and some barely nesting at all. The worked examples
further down (and the fan in `data.md.template`) illustrate the **method**, not a shape to copy —
treat them as "here's how the reasoning goes," then reason the same way from scratch for the good in
front of you. Design the tree like this:

1. **Start from the finished good(s)** the account should sell — derived from the industry, or
   named by the teammate.
2. **Walk every part and ask the make-vs-buy question:** *does the company MAKE this from other
   things, or BUY it finished?*
   - **MAKE → it's a sub-assembly.** Give it its own `[[BOM]]` block (its `[BOM.FG]` is the part;
     its `[[BOM.RM]]` rows are what it's made from), then recurse into *those* parts. Link it into
     its parent as an `[[BOM.RM]]` row carrying `child_bom = true`. In-house steps that make
     something a sub-assembly: **assembling** parts into a module (a motor, a gearbox),
     **fabricating/forming** a shape from raw stock (a guard bent from wire, a pipe cut to size),
     **casting/molding** from raw material (a die-cast arm).
   - **BUY → it's a leaf.** Just an `[[BOM.RM]]` row, no block of its own. Standard commodity parts
     (bearings, capacitors, connectors), **fasteners/hardware** (screws, nuts, washers, pins),
     **raw stock** bought by weight/length (wire, rod, pipe, sheet, granules), and
     **packaging/labels** (cartons, poly bags, stickers, tape) are always leaves — even an
     internally-complex one (a bought bearing is a leaf), because *this* company doesn't make it.
3. **Go deep only where it matters.** A real BOM is deep in the **1–2 branches that are the heart
   of the product** and flat everywhere else — a fan's motor nests 3 levels, but its carton and
   screws hang straight off the top. Don't decompose every branch.
4. **Bound it as a window, not a quota — under a hard ceiling.** Size the tree to the good, never pad
   it to hit a number. Typically **~2–4 levels** deep, *scaling with the good*: a simple product (a
   wooden stool) may be 1–2 levels and 2 BOMs; a complex one (a fan, a battery, an appliance) 3–4
   levels and several BOMs. The higher ceiling (below) leaves room for a genuinely rich good to
   decompose fully — use it only when the product really has that structure; when a part is borderline
   make-or-buy, call it **bought**.

   > **HARD CAP — the deduped unique-item set must be ≤ 50** (finished good + every sub-assembly +
   > every leaf + every **`[[BOM.scrap]]`** byproduct, counted by name). This is a server-load
   > ceiling, **not** a target: `003` counts the items and **aborts before creating anything** if
   > the tree resolves to more than 50, so it can never be exceeded. It is headroom, not a quota —
   > still design the tree to the good (deep in the branches that matter, the rest flat/bought, reuse
   > shared parts) and **budget scrap items into the 50**. If `003` rejects the tree for exceeding 50,
   > **trim it** (fewer or shallower sub-assemblies, prune or merge leaf materials or scrap rows) and
   > re-run from `003`.

**Order the blocks bottom-up.** A child's `[[BOM]]` block **must appear before** the parent that
consumes it, so it is published first: list the deepest sub-assemblies first, then the ones above
them, then the top finished good last. `004` walks the blocks in order and wires each child into
its parent via `child_bom` (you may also pass a `bom_number`/`bom_name` string instead of `true`
to target a specific BOM, but `true` — "link this item's one published BOM" — is what you want on
a fresh account where each sub-assembly has exactly one BOM).

**Typing — a fixed rule that holds for any tree shape:**
- the **top finished good is `"Sell"`**,
- every **sub-assembly is `"Both"`** (it is manufactured *and* consumed as a line in its parent),
- every **bought leaf is `"Both"`** (a purchased input that is also resellable).

This guarantees the downstream scripts always have enough **sell-capable** items (the `"Sell"` FG
plus every `"Both"` item) and **buy-capable** items (every `"Both"` item): the sales scripts
`011_…`/`012_…` need ≥3 sell-side products and the PO scripts `008_…`/`009_…` need ≥2 buyable —
any realistic tree clears both with room to spare. (A `"Both"` sub-assembly is safe: the old worry
that a purchasable finished-good-style item trips BOM-create was the missing `doc_wip_store`, now
fixed.)

**Consistency + prices.** A sub-assembly must use the **same `unit` and per-unit `price`** wherever
it appears — as its own `[BOM.FG]` and as a `child_bom` line in its parent — because reused names
collapse to a single inventory item and the child-link lookup matches on item **+ unit**. Any item
name reused across blocks must agree on `type` and `unit` (first occurrence wins on price). `qty` is
how much of that item this recipe consumes/produces; `price` is the value of that `qty` in INR
(per-unit = `price / qty`). Choose realistic `unit`s (Nos, Pcs, Kg, Gms, Metres, Sqft, Set, Litres,
Sheets, …). The 003 script creates one inventory item per unique name at the per-unit price and
auto-attaches the company's default GST — **do not** put a tax field in the BOM (003 fails fast if
the account has no GST master).

**HSN codes (per item).** Give every BOM row an **`hsn`** — a realistic HSN/SAC code appropriate to
that item, derived like the rest of the seed (e.g. a decorative glass mirror ≈ `7009`, float glass ≈
`7005`, an MDF moulding ≈ `4411`, a copper wire ≈ `7408`). It flows into the item master and then onto
every invoice/OC/PO, so a demo without HSNs looks half-set-up. `hsn` is optional in the schema (blank
is accepted), but **author one for each item** unless the teammate says otherwise. It goes on `[BOM.FG]`,
`[[BOM.RM]]` and `[[BOM.scrap]]` rows alike; reused item names take the first occurrence's HSN.

**Opening stock (avoids negative inventory).** 003 seeds every item with a positive **Current Stock**
so the sales steps (which dispatch stock on invoice/challan) don't drive inventory negative — a common
"why is everything in the red" complaint on fresh demo accounts. A sensible default is applied
automatically; you normally don't set anything. To tune a specific item, add **`opening_stock`** (a
non-negative number) to its BOM row.

**Product images (finished goods only).** For a richer demo, give each **finished good** an
**`image_url`** on its `[BOM.FG]` row — a direct link to a *real* photo of that product (search for a
representative image of the actual good and use its direct image URL; it must resolve to an image, not
a web page). Step 015 creates the "Item Image" field and turns on document image preview; step 016
writes each FG's `image_url` so the photo shows on the item master and on documents. `image_url` is
optional and **finished-good only** — don't put it on RM or scrap rows; omit it to leave an FG without
an image. If you can't find a genuine product photo, leave it blank rather than substituting an
unrelated or placeholder image.

**Realistic costing (optional, per BOM) — charges + scrap.** A real finished good doesn't cost just
its raw materials; it costs **rolled-up material + labour/machinery/electricity/other charges −
scrap recovery**. Make each BOM's cost realistic by adding two optional pieces to its `[[BOM]]`
block — both **agent-derived from how *that* good is made, never hard-coded**, exactly like the tree
itself:

- **`[BOM.charges]`** — an optional table with any subset of `labour` / `machinery` / `electricity` /
  `other` (INR for the FG's `qty`). Derive them from the good's process and scale them to its
  rolled-up material cost: a **forged/machined/cast** part is machinery-heavy; a **stitched, wound,
  hand-assembled** one is labour-heavy; an **energy-intensive** step (heating, moulding, running-test)
  carries electricity; packaging/consumables/QC go under `other`. A simple pack or a pure kit may have
  almost none. Put charges on the BOMs where the work actually happens (a sub-assembly that's wound or
  machined earns its own charges; a trivial one may earn none). Omit the table ⇒ zero charges.
- **`[[BOM.scrap]]`** — optional byproduct rows (`name`, `qty`, `unit`, `price`, `type`), one per
  scrap the process yields. **Scrap is an inventory item** — `003` creates it and **it counts toward
  the 50-item cap**, so budget scrap into the tree (deep branches that cut/wind/machine are where
  scrap comes from: offcuts, turnings, trims, rejects). Its **per-unit price (`price / qty`) is the
  recovery value** credited against the FG's cost — the scrap row itself carries no price. Two
  flavours, agent's choice per scrap:
  - **Sellable scrap** — recovered/sold at its value (e.g. *Copper Scrap*, *Fabric Offcuts*). A normal
    new item.
  - **Reusable byproduct** — fed back into manufacturing: give the scrap the **same `name`** as an
    `[[BOM.RM]]` used elsewhere so the names dedup to one item (it is then both consumed as an input
    and produced as scrap). Use this when the offcut genuinely re-enters production.
  Derive scrap from the good's real waste; goods that produce none (a clean assembly, a repair kit)
  simply omit it.

**Routing & machine planning (optional).** For a manufacturing-heavy demo, give the BOMs real
**production steps** and the **machines/people** that run them — seeded by `017` and attached to BOM
rows by `004`. Four optional, account-level data.md sections, **all agent-derived from how the good is
actually made** (never hard-coded), seeded in dependency order:
- **`[[OPERATOR]]`** — the people (`code`, `name`, `wage_per_hr`).
- **`[[WORKSTATION_GROUP]]`** — families of machines (`name`, `cost_per_hr`, optional `operator` by
  code, optional shift `start_time`/`end_time`/`working_days` — sensible defaults applied).
- **`[[WORKSTATION]]`** — individual machines (`name`, `group` by name, `cost_per_hr`, optional
  `operator`, optional maintenance dates).
- **`[[ROUTING_OP]]`** — the steps themselves (`number` (unique), `name`, optional `desc`, optional
  `workstation_group` / `workstation` / `operator` references). The machine/operator rides on the op.

Then give a BOM row a **`routing = ["OP1", "OP2", …]`** (an ordered list of `[[ROUTING_OP]].number`s)
on its `[BOM.FG]` or `[[BOM.RM]]` — the steps that make THAT item, in order. Design the steps to the
real process (e.g. a forged gear: *Cutting → Forging → Machining → Heat-Treat → Inspection*), assign
each to a fitting machine/group, and put routing where the work happens. It's entirely optional — omit
all four sections (and all `routing` keys) for a demo with no routing. Keep the master set modest
(a handful of ops/machines that the BOMs actually reference); every op a row lists must be defined
under `[[ROUTING_OP]]` or `004` fails fast.

Keep both **consistent with the good and under the cap**: material items + scrap items together must
stay ≤ 50 (`003` still aborts above 50). The fan in `data.md.template` shows the shape — labour-heavy
charges on the wound stator, assembly charges on the motor, assembly+packaging charges on the fan,
copper scrap at the stator and sheet-metal scrap at final assembly (20 items: 18 material + 2 scrap).

**Flat is still an option.** If the teammate just wants a quick, non-realistic seed, a **flat set of
single-level BOMs** — each finished good → a few bought raw materials, no `child_bom` — still works.
Offer it, but the **default is the realistic multi-level tree** above.

Every name, item, unit, and price must be **relatable to the stated industry**. The examples below
exist to show that **structure is derived from the good** — notice how differently each one nests.
They are illustrations of the method, **not** shapes to reuse; design the tree for the actual good
you're given, even if it looks nothing like any of these.

- *Table fan (electro-mechanical → deep, nests at the drivetrain).* 3 levels: **Stator** ←
  copper winding wire, stamping core, insulation (bought) → rolls up into **Motor Assembly** ←
  stator + bearing, capacitor, shaft, housing → rolls up into **Table Fan** ← motor + blade,
  guards, base, regulator, carton, fasteners. The depth lives entirely in the motor; the rest of
  the fan is flat bought parts. (This is the shape in `data.md.template`.)
- *Cotton shirt (cut-and-sew → shallow, nests at a stitched component).* 2 levels: **Collar** ←
  collar fabric + interlining + thread (bought/consumed) → rolls up into **Shirt** ← collar + cut
  body panels (from bought Fabric, Metres), buttons, sewing thread, care label, polybag. Fabric is
  a bought raw material consumed by the metre; only the collar is a real sub-assembly.
- *Garam masala pack (process/FMCG → shallow, nests at an intermediate blend).* 2 levels:
  **Spice Blend** ← turmeric, coriander, cumin, chilli (bought by Kg) → rolls up into **Masala
  100g Pack** ← spice blend + stand-up pouch + label. Quantities are fractional weights; packaging
  is leaves. No hardware, no deep tree — the "manufacturing" is the blend.
- *Plumbing repair kit (assortment → genuinely flat, no sub-assembly at all).* 1 level: **Repair
  Kit** ← washers, O-rings, PTFE tape, adapters, screws — all bought and just packed together.
  Some goods legitimately don't nest; don't invent sub-assemblies that aren't real.

(A **flat single-level seed** — every finished good → a few bought raw materials, no `child_bom` —
is also the quick opt-in alternative when a teammate wants something fast rather than realistic;
e.g. a window maker: Sliding Window / Glass Door (`"Sell"`) each ← aluminium section, float glass,
handle set, door lock, gasket, screws (`"Both"`).)

Show the generated finished good(s) + the BOM tree (indented so the nesting is visible) to the
teammate so they can accept, edit individual entries, or override entirely. If they decline to give
an industry, fall back to the template defaults for the counter-party names and the BOM.

**Default to the realistic multi-level tree; offer flat as the quick alternative.** When you present
the BOM(s) for confirmation — before any script runs — lead with the multi-level tree you designed
(showing which parts are made-in-house sub-assemblies vs. bought leaves, and how deep it nests), and
mention that a flat single-level seed is available if they'd prefer something quick. Only drop to
the flat shape if the teammate asks for it.

### Step 4 — Confirm the final seed values with the user

Before running anything, print a clean summary of every value that will be written to `data.md`,
covering: credentials, company profile, owner contact, counter-party company names, the
**BOM tree** — show it indented so the nesting is visible (the top finished good, each
sub-assembly under its parent, and the bought leaves), with qty, unit, name, price-for-qty and
type per row, and mark which parts are sub-assemblies (`child_bom`); when a BOM carries **costing**,
show its `[BOM.charges]` (labour/machinery/electricity/other) and its `[[BOM.scrap]]` byproduct rows
(name, qty, unit, recovery price, and whether sold or reused) under that BOM — and the company logo
(`LOGO_PATH`, or "none — logo step skipped" when empty). Mark which values came from the user vs. which fell back to defaults. **Do not include any
constants from the Python scripts** (contact first/last names, phones, addresses inside the
counter-parties, etc.) — they are not user-facing. **Do not include `BASE_URL`** in the summary
unless the teammate explicitly overrode it with a specific URL — in that case show the overridden
base URL so they can confirm the target env. Otherwise it is fixed infrastructure, not a tunable.

Wait for the teammate to confirm ("yes / go / proceed") before continuing. If they want to change
anything, edit and reprint.

### Step 5 — Write `scripts/data.md`

Write the confirmed values into a single fenced ```toml block at `scripts/data.md`, sibling of the
`.py` files. Preserve the section comments from the template. The loader regex rejects anything
other than a single fenced toml block.

### Step 6 — Run the scripts (prerequisites serial, documents in parallel)

The run splits into two phases. **Phase 1 (`000`–`003`) is strictly serial** — each step depends on
the previous step's server-side state (account → counter-parties → units → inventory items), so it
runs in numeric order and **halts on any failure**. **Phase 2 (`004`–`013`) runs concurrently** —
these steps don't read each other's output (each builds its own documents from the inventory items
`003` seeded and the counter-parties `001` created), so they run in parallel **by lane** — grouped by
document family, since same-family steps share a document-number series and must stay serial within
their lane (see the lane table below). **`004_create_bom.py` no longer needs to run "immediately
after" 003** — it only needs 003 to have finished, which Phase 1 guarantees before Phase 2 starts. The
BOM is still not a dependency for any later step, so its outcome never affects the rest of Phase 2
(see **failure tiers** below).

**Phase 1 — prerequisites, strictly serial (halt on failure):**

```bash
for s in 000_account_setup.py 001_add_network_companies.py \
         002_add_master_units.py 003_add_inventory_items.py \
         014_set_inventory_entry_qir.py \
         015_configure_item_image.py 016_set_fg_images.py \
         017_seed_routing_masters.py; do
  python3 "scripts/$s" || { echo "PREREQ FAILED: $s — halting"; exit 1; }
  sleep 3
done
```

`014_set_inventory_entry_qir.py` is a **Phase-1 configuration step** — despite the higher number it
runs here (not in Phase 2), because it sets a company setting the Phase-2 PO/QIR lane (`008`–`010`)
depends on: it flips the raw-material inventory-entry side so stock updates on **GRN/QIR** instead of
plain Inward. It only needs the account to exist (`000`); it is idempotent (re-running when already
configured is a no-op) and touches no document series, so its position within Phase 1 is flexible —
it is listed last so the item-seeding order (`000`–`003`) is left unchanged.

`015_configure_item_image.py` and `016_set_fg_images.py` are **Phase-1 steps** (despite their
higher numbers): `015` creates the URL-type **"Item Image"** custom field on items and turns on the
per-document "Image Preview" display option; `016` writes each finished good's `image_url` (from
data.md) into that field. `016` must run **after `003`** (the items must exist) and **after `015`**
(the field must exist), so both are listed last in the serial loop. Both are idempotent and need no
document series. `016` is a no-op when no finished good declares an `image_url`.

`017_seed_routing_masters.py` is a **Phase-1 step** (despite the higher number): it seeds the
machine-planning masters — operators, workstation groups, workstations, and routing operations —
that `004_create_bom.py` (Phase-2 `bom` lane) attaches to BOM rows. It must run **before Phase 2**,
only needs the account (`000`), is idempotent, and is a **no-op when data.md declares no routing
sections**, so it is listed last in the serial loop.

If any of `000`–`003` (or the `014`/`015`/`016`/`017` config steps) exits non-zero, **stop** — show
the failing script's stderr/stdout tail and do not launch Phase 2. Nothing downstream can work without the shared
prerequisite state.

**Phase 2 — document steps, run them in parallel BY LANE (each non-fatal):**

The document steps don't read each other's *data*, but many **share a document-number series**, and
that makes a naive "fan all ten out at once" unsafe. The three OCs (`005`/`006`/`007`) all draw from
the `oc` series; the three POs (`008`/`009`/`010`) from the `po` series; the enquiry/quotation pair
(`011`/`012`) from the SE/SQ series (and their child challans/invoices share per-type series too).
**If two steps of the same family run concurrently they grab the same next number and the second one
409s ("duplicate document number").** So parallelise **by lane**, not flat:

- run each document **family as its own serial lane** — one step at a time within the lane, so it
  never collides with its siblings; but
- run the **lanes in parallel** with each other — different families use different series, so they
  overlap safely.

The lanes:

| Lane  | Steps (run SERIALLY, in order)                              | Shared series                       |
| ----- | ----------------------------------------------------------- | ----------------------------------- |
| BOM   | `004`                                                       | — (standalone)                      |
| OC    | `005` → `006` → `007`                                       | `oc` + sales challan / invoice      |
| PO    | `008` → `009` → `010`                                       | `po` + inward / QIR / PRDC / invoice|
| SE/SQ | `011` → `012`                                               | SE / SQ                             |
| Logo  | `013`                                                       | — (standalone)                      |

Five lanes run at once, so the run finishes in about the time of the **longest lane (~3 steps)** — not
all ten serially — and with **no same-series collisions**. Each step stays **non-fatal**: a failure is
logged and the rest of its lane (and the other lanes) carry on. Collect each step's outcome from its
log for the Step 7 report.

**Run the launcher with `bash`, not `sh`** — it uses `bash` features (`local`, background jobs,
`wait`); under `sh` it misfires (a prior run mis-reported a clean `000` as failed for exactly this
reason). This is *one illustrative* launcher — adapt freely, it is not a mandated script:

```bash
cd scripts && mkdir -p logs
run_lane() {   # $1 = lane label; $2.. = scripts to run SERIALLY within the lane
  local lane="$1"; shift
  for s in "$@"; do
    if python3 "$s" > "logs/${s%.py}.log" 2>&1; then echo "OK   [$lane] $s"
    else echo "SKIP [$lane] $s (see logs/${s%.py}.log)"; fi
  done
}
run_lane bom  004_create_bom.py &
sleep 2   # small stagger spreads the per-script login burst across lanes
run_lane oc   005_create_oc_first_buyer.py \
              006_create_oc_second_buyer_with_challan_invoice.py \
              007_create_oc_invoice_split_challans.py &
sleep 2
run_lane po   008_create_po_inward_invoice.py \
              009_create_po_inward_60pct_second_seller.py \
              010_create_po_split_inwards_qirs_prdc_invoice.py &
sleep 2
run_lane sq   011_create_three_sales_enquiries_with_sq.py \
              012_create_three_sales_quotations_with_deal_status.py &
sleep 2
run_lane logo 013_upload_company_logo.py &
wait
```

If you still see 429s, launch **fewer lanes at a time** (e.g. BOM + OC + PO first, then SE/SQ + Logo)
— never widen beyond the five lanes, and never break a lane into parallel same-family steps.

`013_upload_company_logo.py` is a no-op when `LOGO_PATH` is empty in `data.md` — it logs that the
upload was skipped and exits `0`, so it is safe to always include.

**Throttle-safe pacing — YOU (the agent) manage this, not the scripts.** The scripts make raw API
calls and do **no** rate-limit handling of their own; pacing and recovery are your job. In **Phase 1**
leave a **few seconds between the serial steps** (≈3s is a fine default). In **Phase 2** the
**number of parallel lanes is the pacing knob** — five lanes (with the 2s launch stagger) keep the
burst under the backend's per-minute ceiling. Use your judgment: if you start seeing throttling,
**run fewer lanes at once** (down to one lane = fully serial) and lengthen the stagger; if everything's
flowing, five is fine. Do **not** split a lane into parallel same-family steps to go faster — that
both trips throttling and races the shared document-number series (409s).

**Handling throttle / rate-limit errors — react intelligently.** The Tranzact backend rate-limits
bursts of calls, usually surfacing as **HTTP 429** (or a body mentioning "throttled" / "rate limit" /
"too many requests"). It never aborts the run — reason about it and recover:

- **In Phase 1** (serial): when a prerequisite fails this way, wait the right amount — look for a hint
  in the response (`Retry-After` header, a `retry_after` / `wait_seconds` field, or a message like
  `"available in 42 seconds"`; round up +2s, or ~30s with no hint, longer if it's already thrown
  twice) — then **re-run that same prerequisite** and continue. Scripts aren't idempotent, so re-runs
  redo work; prefer to *avoid* throttling by pacing. If the same prerequisite throttles to failure
  twice in a row after waiting, stop and report — the backend may be degraded.
- **In Phase 2** (parallel): a 429 shows up as one step's non-zero exit in its log. Treat it as one
  more non-fatal skip (see below) — **don't re-run it inside the lanes** (re-running a non-idempotent
  step while its lane-mates are mid-flight risks duplicate documents). Instead, if throttling appears,
  **run fewer lanes and let them finish**, then re-run any throttled step **alone** afterwards. If
  throttling is pervasive, drop to one lane at a time (fully serial) for the rest of the run. Before
  re-running a step that got *partway* (e.g. a PO created but its closing invoice 429'd), check what it
  already created and only fill the gap — a blind re-run duplicates the whole chain.

(Rationale: this is a skill — keep the scripts as lean, deterministic automations and let the agent
handle situational things like rate-limiting with judgment, rather than hard-coding retry logic.)

**Two failure tiers — prerequisites (`000`–`003`) are fatal; document steps (`004`–`013`) are each
non-fatal.** The run splits cleanly along the two phases:

- **Phase 1 (`000`–`003`) is a hard prerequisite chain** (account → counter-parties → units →
  inventory items). Every later step reads this shared state, so if any of `000`–`003` fails, **halt**
  — show the failing script's stderr/stdout tail and stop. Nothing downstream can work without them.
- **Phase 2 (`004`–`013`) steps are data-independent.** Each one builds its own documents (BOM,
  OCs, POs, Inwards, Invoices, QIRs, SEs, SQs, logo) from the shared items (`003`) and counter-parties
  (`001`) — **none of them reads another's output** (verified live: OC, PO, Inward, Invoice and SQ all
  create fine on an account where the BOM/QIR/SE steps never ran). So a failure in one **must not**
  affect the others. They are safe to run concurrently **across lanes** — the one coupling is the
  shared document-number series *within* a family, which the lane grouping serialises (see Phase 2).

Therefore, **whenever any Phase 2 step exits non-zero for any reason** (examples: **HTTP 426
`PremiumFeatureException`** — a premium feature is off, keys `bom`/`grn-qir`/`ncd` for
`004`/`010`/`011`; **HTTP 500 `"Something went wrong!"`** — a backend error, seen on `004`
`/production/bom/create/` in production; a throttling 429; a timeout; anything else):

1. Log the note **prominently, with the real error** read from that step's `logs/NNN_*.log` — e.g.
   *"⚠️ Step `004_create_bom.py` FAILED (HTTP 500 — Something went wrong!) — skipped. The remaining
   steps don't depend on it. Re-run this step later once the cause is resolved."* Show the actual
   status code / message so the failure is **visible, not silently swallowed**.
2. Let the rest of the Phase 2 pool finish; the failed step is simply skipped. Do **not** re-run it
   inside the fan-out (a throttled step can be re-run **alone** afterwards — see throttle handling).
3. Remember which steps were skipped so they all surface in the Step 7 report.

So the only thing that halts the run is a failure in a **Phase 1 prerequisite** (`000`–`003`), or a
Phase 1 throttling failure that keeps recurring after waiting. Any Phase 2 (`004`–`013`) failure is
skipped, logged, and reported — you get as much of the demo as the backend allows, never an empty
account.

If `requests` is somehow missing from the sandbox (shouldn't happen, but possible on certain
locked-down deployments), `pip install requests` inside the sandbox and retry. Do **not** ask the
teammate to install anything on their own machine.

### Step 7 — Report credentials

On success, print a clean summary to the teammate:

```
✅ Demo account ready
  Email:    <EMAIL>
  Password: <PASSWORD>
  Company:  <COMPANY_NAME>
```

If — and only if — the teammate overrode the base URL with a specific value, add a
`Base URL: <BASE_URL>` line to the summary so they know which env the scripts ran against. When the
default template base URL was used, omit it entirely.

If `EMAIL` ends in `.test`, always add this next step to the report. The account's login is blocked
1 hour after signup until its email is verified, and a `.test` address can't receive the OTP email:

```
⚠️ Verify this account before sharing it:
  Ops dashboard → Company → Verify Demo Account → enter <EMAIL> → Send OTP
  The OTP comes to your own registered mobile number, not to the demo email.
```

The dashboard must be on the same server as the account: **Production** for the default base URL,
**Training** if the teammate overrode it with a staging URL. On the wrong server the account is not found.

Only TranZact staff with ops dashboard access can do this; anyone else should ask the ops team. If
`EMAIL` is a real inbox, say instead that the first login after 1 hour asks for an OTP sent to it.
Never ask the teammate to paste an OTP into the chat.

Mention the OCs, units, and inventory were seeded. For the logo: if one was uploaded (from a
supplied file, or one you fetched from the company website), note it; if `LOGO_PATH` was empty,
note the account has no logo. **List every document step
(`004`–`013`) that was skipped, with the reason** — e.g. *"⚠️ Skipped: BOM (004) — HTTP 500 backend
error; QIR chain (010) & Sales Enquiries (011) — premium feature not enabled. Everything else was
seeded. Re-run those scripts later once the cause/feature is resolved."* — so the teammate knows
exactly what's on the account and what can be added, and whether a skip was a premium gate or a real
backend error worth reporting.

## Hard rules

1. **Never modify the bundled Python scripts.** Files under `scripts/*.py` are executed-only inside
   the sandbox — read access is fine, write access is forbidden. If a script fails, surface the
   error. Do not patch, monkey-patch, copy-and-edit, or rewrite. The scripts are signed-off
   automations shipped as-is with the skill.
2. **Never expose constants from the `.py` scripts to the teammate.** Only values that originate in
   `data.md.template` or the teammate's own answers are user-facing. Contact names, phone numbers,
   counter-party addresses, derived email formulas, and similar internal details stay hidden.
3. **Always ask the teammate for every value in the input table.** No silent default usage.
   Accept "use default" / "skip" as a valid answer, in which case fall back to the template value
   for that field. **Exceptions:** `BASE_URL` is never asked about and defaults verbatim from
   `data.md.template`, but the teammate MAY override it by explicitly naming a different base URL —
   in which case use theirs and show it in the final report (Step 7); it is otherwise never shown.
   `PASSWORD` is never asked — carried verbatim from `data.md.template` into `data.md`.
4. **Counter-party names and BOM contents must be relatable to the demo company's industry.**
   Always ask the teammate what the demo company does, then derive coherent, industry-appropriate
   names, a realistic BOM tree, units, and prices. Do not mix items from unrelated industries. The
   `[[BOM]]` blocks are the sole source of truth for which inventory items and UoMs end up on the
   account — there is no separate `INVENTORY_ITEMS` config. **Size the BOM to the good, not to a
   fixed count** (see "Author the BOM tree"): decompose it into a realistic multi-level tree —
   made-in-house parts become sub-assemblies with their own BOMs, bought parts are leaves — deep in
   the 1–2 branches that matter, ~2–4 levels, scaling with the product. Type the **top finished
   good `"Sell"`** and **every sub-assembly and bought leaf `"Both"`**; that always clears the
   downstream minimums (≥3 sell-side, ≥2 buyable). Optionally give each BOM **realistic costing** —
   `[BOM.charges]` and `[[BOM.scrap]]` byproducts (see "Realistic costing") — derived from how the
   good is made, never hard-coded. **Never exceed the hard cap of 50 unique items**, counting
   material **and scrap** items — `003` enforces it and aborts the run (creating nothing) if the
   deduped set resolves to more than 50.
5. **Always confirm the full seed-value summary before execution.** Print every value about to be
   written to `data.md`, mark user-supplied vs. default, and wait for explicit go-ahead.
6. **Phase 1 (`000`–`003`) runs strictly in numeric order, never in parallel** — each step assumes
   the prior step's server-side state. **Phase 2 (`004`–`013`) runs in parallel BY LANE** — group the
   steps by document family (BOM / OC / PO / SE-SQ / Logo), run each family serially within its lane,
   and run the lanes concurrently (see Step 6). Same-family steps **must never run at once** — they
   share a document-number series and collide (409 duplicate number). Run the launcher with `bash`,
   not `sh`. Never reorder Phase 1, never promote a Phase 2 step ahead of Phase 1.
7. **Never reuse an email.** Signup fails on duplicates. Always confirm with the teammate.
8. **Never ask the teammate to run code or install anything locally.** All execution happens inside
   the sandbox. Their job is to chat.
9. **`scripts/data.md` is sandbox-local and ephemeral.** It holds the demo's credentials but is
   discarded with the sandbox; no commit/storage concerns.
10. **Default to a realistic multi-level BOM tree; flat is the opt-in alternative.** Decompose the
    good into sub-assemblies (made-in-house) and leaves (bought), nesting via `child_bom` and
    ordering child blocks before their parents. Present that tree for confirmation and mention a
    quick flat seed is available; only build flat if the teammate asks for it.

## Troubleshooting

- **Signup 400 "email already exists"** → ask for a different `EMAIL`, rewrite `data.md`, restart at
  step 6.
- **Login shows "Email Verification Required"** → the account is more than 1 hour old and not verified.
  For a `.test` email, verify it from the ops dashboard (see Step 7); no re-run is needed.
- **Onboarding step fails after signup succeeds** → the account exists but is half-baked. Ask the
  teammate to pick a new email; do not try to resume.
- **OC steps fail with "counter-party not found" or "item not found"** → step 1/2/3 didn't complete
  cleanly. Re-run from `000_` with a fresh email.
- **PO/Inward/QIR/PRDC steps (007–009) fail with "supplier not found" or "no buyable products"** →
  step 1/3 didn't seed a supplier counter-party or buy-side items. Re-run from `000_` with a fresh
  email. The 60%-partial-inward and the QIR/PRDC chain assume the supplier has at least one
  buyable product with a delivery location configured.
- **SE/SQ steps (011–012) fail with "Need at least 3 sell-side products with a GST tax mapping"** →
  the BOM didn't include enough sell-capable items. Re-run from `000_` with a fresh email and a BOM
  that follows the typing rule — the top finished good `"Sell"` and **every sub-assembly and bought
  leaf `"Both"`** — which makes every item sell-capable, far above the ≥3 the script needs. 003
  auto-attaches GST, so as long as the account has a GST master under Settings → Tax Options, every
  item created will carry one.
- **PO steps (008–009) fail with "Need 2 buyable goods for supplier"** → the BOM had fewer than
  2 buy-capable items. Ensure sub-assemblies and leaves are typed `"Both"` (every `"Both"` item is
  buy-capable) — any realistic tree clears this — then re-run from `000_` with a fresh email.
- **`002` (units) aborts on HTTP 409 "already exists" for a base unit (e.g. `Nos`, `Kg`)** →
  environment-specific (seen on `mstag`), **not** universal — don't treat it as fatal and don't
  edit the bundled script (hard rule 1). On some envs a freshly-onboarded company's master-UoM list
  comes back empty while base units are **globally reserved**, so `002`'s create hits a 409 and,
  being a prerequisite, halts. Recover by hand and continue:
  1. **Seed the required units yourself** via the same endpoints `002` uses (read with
     `POST /api/v3/settings/master-uom/list`, then the master-uom create), **tolerating the 409** —
     a 409 "already exists" means that unit is satisfied, so move on. The create may return a
     **benign HTTP 500 from response serialization *after* the row is created**; confirm by
     re-posting (a 409 back = it exists) rather than treating the 500 as a failure.
  2. **Check the company's own `master_units`** (from `003`'s `get_details_for_add_items/`). If a
     reserved base unit like `Nos`/`Kg` still isn't attached to this company and no attach path is
     exposed, **remap that unit label in `data.md`** to an equally-standard one that creates and
     attaches cleanly (`Nos`→`Pcs`, `Kg`→`Kgs`) — leave item names, quantities, prices and BOM
     structure unchanged; only the label differs.
  3. **Re-run `003`** and carry on with the rest of the run. **Flag the remap in the Step 7 report**
     as an environment adaptation (not a data issue), and note it's worth reporting to the TranZact
     backend team (fresh-company UoM list empty + base units reserved-but-unattached). Do **not**
     bake any of this into `002` — it doesn't happen on every env.
- **003 fails with "No GST tax master found on the company"** → the account doesn't have GST
  enabled in Settings → Tax Options. Toggle on GST 18% (or any GST rate) and re-run from `003_`.
- **Any document step (`004`–`013`) fails** → those steps are mutually independent, so **any
  failure among `004`–`013` is non-fatal** — do NOT abort the run. Log the real error, skip that
  step, and continue with the next one. (A failure in a **prerequisite** `000`–`003` is different —
  that halts, since everything downstream needs it.) Common causes:
  - **HTTP 426 / `PremiumFeatureException`** — a premium feature isn't enabled (keys: `004` = `bom`,
    `010` = `grn-qir`, `011` = `ncd`). Enable it on the account, then re-run just that script.
  - **HTTP 500 `"Something went wrong!"`** — seen on `004` (`/production/bom/create/`) on some
    environments (production). This is a backend-side error, not a data problem; report it to the
    Tranzact team (see the isolation step below) and re-run `004` once it's fixed.
  Note the skipped steps in the final report; no need to re-run from `000_` to add them later.
- **BOM (`004`) 500 — how to isolate whether it's Tranzact's bug or our data** → the known payload
  cause (a missing `doc_wip_store`) is already fixed in `004`, and `"Both"` sub-assemblies create
  fine, so a 500 now is most likely backend-side. To confirm, on an env where the create is
  reachable test the **shipped `data.md.template` tree** (a known-good multi-level BOM): if that
  500s too, it's the endpoint — capture the full response body / server trace and hand it to
  Tranzact engineering. If only the generated BOM 500s, diff it against the template for a malformed
  row (bad unit, child block listed after its parent, inconsistent sub-assembly unit).
- **013 logo step fails with "LOGO_PATH file not found"** → the path in `data.md` doesn't resolve
  inside the sandbox. Confirm the image (a supplied file, or one you fetched from the company
  website and saved) is at that path, or clear `LOGO_PATH` to skip the logo. The rest of the
  account is already seeded — just re-run `013_` after fixing the path; do not re-run from `000_`.
- **Connection refused / DNS error hitting `BASE_URL`** → confirm the env URL is correct and the
  Tranzact backend is up; sandbox cannot reach private/VPN-only hosts.
- **`ModuleNotFoundError: requests`** → run `pip install requests` inside the sandbox and retry.

## Maintenance — script source of truth & sync

The step scripts under `scripts/` are a **verbatim mirror**. The **source of truth** is the
automation project in the QA repo:

```
qa/generated/automations/demo_account_setup/   <-- edit here (source of truth)
.claude/skills/demo-account-setup/scripts/      <-- mirror shipped with this skill
```

Every numbered step script (`NNN_*.py`) must be byte-identical between the two. Only the
auxiliary files differ on purpose: the automation dir keeps a filled `data.md` (real creds) and
`__init__.py`; the skill ships a blank `data.md.template` instead — never copy a filled `data.md`
into the skill.

**When you change a script**, make the edit in the automation dir, then re-sync the mirror and
repackage:

```bash
# 1. re-sync the mirror from the source of truth
cp qa/generated/automations/demo_account_setup/*_*.py \
   .claude/skills/demo-account-setup/scripts/

# 2. verify no drift (exit 0 = in sync)
python qa/check_demo_skill_sync.py

# 3. repackage the uploadable skill zip (excludes caches)
cd .claude/skills && rm -f /tmp/demo-account-setup.zip && \
  zip -r /tmp/demo-account-setup.zip demo-account-setup \
  -x '*/__pycache__/*' -x '*.pyc'
```

`python qa/check_demo_skill_sync.py` is the guardrail — run it after any change (or in CI) to
catch a skill bundle that has drifted behind the automation project.
