<!-- strategy_spec_template.md -->
<!-- Strategy spec template — Stage 1 intake format. -->
<!-- Fill in every field. Leave nothing blank. A spec with a missing or -->
<!-- empty field fails intake and is not registered. -->
<!-- The spec is the contract: Stage 3 implements it exactly as written. -->
<!-- Frozen once registered as the baseline version — never edited in place. -->

# Strategy name
<!-- One line: the strategy's name, e.g. ORB Cash Open. -->

# Source
<!-- Where the idea comes from: paper, author, link, or "Muse proposal". -->
<!-- A Muse-proposed idea must cite a Tier 1 source or a documented -->
<!-- mechanism (plan Section 3.15, Step 5). -->

# Hypothesis
<!-- The testable claim: what the strategy predicts will happen. -->
<!-- 1-3 falsifiable statements. Not the story for why — that is Mechanism. -->

# Mechanism
<!-- The story for WHY the edge should exist: the causal mechanism. -->
<!-- The family is decided from this field alone (plan Section 3.1). -->
<!-- Same mechanism on a different market or timeframe is the same family. -->
<!-- Include the mechanism class (e.g. momentum, mean reversion) and the -->
<!-- reason the edge exists. If the paper tested a different instrument, -->
<!-- note the source instrument and the target instrument here (proxy / -->
<!-- transfer rule, plan Section 3.15). -->

# Entry
<!-- The entry rule, exactly: trigger condition, timing window, direction -->
<!-- (long / short / both), maximum trades per day or per period, and any -->
<!-- other condition. Include any setup the entry needs (e.g. the opening -->
<!-- range the entry is measured against). -->

# Exits
<!-- Every exit in the spec, exactly: stop loss level, take profit level, -->
<!-- time exit, and any other exit. The label set is exactly this exit set -->
<!-- (plan Section 3.5): SL and TP only = 2 labels; plus a time exit = 3. -->

# Sizing
<!-- Risk per trade, position size calculation, and any cap. -->

# Parameters
<!-- Every free parameter with its tested value. One line per parameter. -->
<!-- These are the values Stage 3 puts in the code, exactly — no rounding, -->
<!-- no "improving" a value. -->

# Instruments
<!-- Which instruments, from the 6 active in instruments.json. -->
<!-- If the source tested a proxy (e.g. NQ futures for US100.cash), record -->
<!-- the source instrument and the target instrument, and what differs -->
<!-- (session, costs, microstructure) — plan Section 3.15. -->

# Timeframes
<!-- Timeframe(s), session, and history range the spec covers. -->
