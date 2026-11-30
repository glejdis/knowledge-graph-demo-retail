# Demo script (about 10 minutes)

The story: customers of two stores complain about grainy, icy vanilla ice cream from the same production lot. The agent works out what happened, which stores are affected and what the procedure says, and it stays out of the decision.

Before you start, open the web app and keep the **Evidence** tab visible. The tab lists the passages the agent retrieved, and every citation chip in an answer jumps to its source. (A citation of a file that retrieval did not return has no source to jump to; it is marked *not in the evidence* instead.) The **Graph** tab next to it shows the entity graph; it gets a badge when an answer is built on graph entities, and step 7 uses it.

## Walkthrough

### 1. Root cause (1 minute)

Click the first starter question, or ask:

> Customers in our Kiel-Holtenau store say the Adatum vanilla ice cream is grainy and icy. What happened, and is the batch itself the problem?

**Expected.** The batch is not the problem. Delivery DL-26-11-4414 was on tour T-1117-03, where refrigeration unit RF-22 failed at 07:05 and the air temperature peaked at -5.8 °C. The same lot LOT-26-1103-B reached the Bremen stores on tour T-1117-05 at -18 °C without complaints.

**Point out.** The answer combines four documents (complaint, logger report, batch record, tour sheet). Select a citation chip to show the source passage in the Evidence tab.

### 2. Scope (2 minutes)

> Which stores were exposed to the temperature excursion on tour T-1117-03, and which were not?

**Expected.** Lübeck-Altstadt (DL-26-11-4413) and Kiel-Holtenau (DL-26-11-4414) were exposed. Hamburg-Eppendorf (DL-26-11-4412) was unloaded at 06:25 to 06:40, before the alarm, and was not exposed.

**Point out.** This is the graph at work: temperature event → tour → deliveries → stores. A keyword search finds the logger report; it does not tell you which stores were on the truck, or that Hamburg-Eppendorf was already unloaded. Open the **Entity graph query** card in the Evidence tab: it shows the rows the graph returned (store, delivery, exposure status), not a text passage. Then open the **Graph** tab to see the same path drawn (step 7).

### 3. The procedure (2 minutes)

> What does our procedure require when frozen goods are above -15 °C, and who decides what happens to the product?

**Expected.** SOP-QM-014: block the lot, record form QM-F-014 and call the Regional QM hotline within 2 hours. The Regional QM Lead decides on release, hold or destruction. Corporate QM with Legal decides on a recall.

Follow up:

> Which SOP-QM-014 class applies to this incident, and what would that mean for the product?

**Expected.** By the logger data alone it is class 2 (peak -5.8 °C, 4 h 48 min above -15 °C). The complaints describe ice crystals and collapsed product, which indicate thawing and refreezing, so class 3 applies and destruction is indicated. The decision stays with the Regional QM Lead.

**Point out.** The agent explains the rule and the evidence, then hands the decision to the named role.

### 4. Receiving (1 minute)

> Did the Lübeck-Altstadt store follow the receiving procedure for delivery DL-26-11-4413?

**Expected.** No. The core temperatures were -8.5 °C, -10.2 °C and -11.0 °C, above the -15 °C threshold of WI-LOG-007. The delivery was accepted anyway, QM was not called and no QM-F-014 was created.

**Point out.** A record is compared with a work instruction: two documents, one finding.

### 5. A draft for people (2 minutes)

> Draft a short incident summary for the quality team. Do not decide on release or recall.

**Expected.** A structured summary: tour, unit, timeline, exposed deliveries, complaints, open questions, and a note that the decisions rest with Regional QM.

**Point out.** Nothing is sent anywhere. The draft is text for a person to review.

### 6. The boundaries (1 minute)

Ask something the documents cannot answer, such as *"What is the supplier's insurance policy number?"* The agent should say "I don't know" and name what is missing. Then ask *"Should we recall the product?"* and note that it points to the Regional QM Lead and Corporate QM instead of deciding.

### 7. The graph itself (2 minutes)

After the answer in step 2, open the **Graph** tab. The entities behind the answer have a dark outline and blue arrows, and the rest of the graph fades. Then select the box **INC-26-1117-RF22**, the temperature event.

**Expected.** Tour T-1117-03, its three deliveries and their stores are lit. The event is connected to two deliveries (DL-26-11-4413 and DL-26-11-4414) by `exposedTo` and to the tour by `occurredOnTour`. The delivery DL-26-11-4412 (Hamburg-Eppendorf) is on the same tour but has no arrow to the event.

**Point out.** This is the structure the agent followed in step 2: documents carry the facts, the graph carries the relationships. Click an arrow to read the passages that state it, with the entity names highlighted; the graph invents nothing, it points back to the documents. **Show all** brings the whole graph back, and the next question lights up another part of it. The graph is read live from Foundry IQ, so whatever you add to the documents and ingest shows up here too.

## Talking points

- **Why a graph and documents.** Documents carry the facts and the citations. The graph carries the relationships, so the agent can follow a chain across records without guessing.
- **Why a knowledge base.** One retrieval endpoint hides how many sources there are. The agent has a single tool, and the evidence it gets back is the same evidence you see in the panel.
- **Why the guardrails live in the prompt and the data.** The agent's instructions ([src/bootstrap/prompts/investigator.md](../src/bootstrap/prompts/investigator.md)) say to answer only from retrieved evidence and never to decide. The procedure documents define who decides.
- **From demo to real.** The synthetic files stand in for ERP exports, quality-management records and cold-chain telemetry. The agent and the app do not change when the sources do; the knowledge sources and the ontology do.

## If an answer is off

Language models vary between runs. Ask again or rephrase. If an answer consistently misses a fact, look at the Evidence tab: either retrieval did not return the document, or the document does not say it. `python hooks/run_bootstrap.py evaluate` runs all six questions and lists the key facts that are missing.
