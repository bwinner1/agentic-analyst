Implemented [Ask your data](C:/Hackathons/agentic-analyst/app/pages/3_Discuss.py) with upload and source selection, the five-department Sensor Hero Case, live progress, and answer cards with proof, timing, privacy, cost, and evidence downloads.

Polished the three-step workflow on [Home](C:/Hackathons/agentic-analyst/app/Home.py), added the analyst settings helper in [common.py](C:/Hackathons/agentic-analyst/app/common.py), and added 10 offline tests in [test_discuss_page.py](C:/Hackathons/agentic-analyst/tests/test_discuss_page.py).

**Verification**  
Focused suite: **18 passed**. Full suite: **315 passed, 22 skipped**. A local Streamlit smoke test also verified the seven-source Hero Case and a scripted answer.

**Engine follow-ups**  
`Workspace.source_cards()` reads dataset rows locally to count points before selection. Storing those counts in the catalog would let the picker display them without opening unticked datasets. `DocumentStore` indexes `.txt` fallbacks as text, so delimited `.txt` files would need engine support to appear as attached tables.