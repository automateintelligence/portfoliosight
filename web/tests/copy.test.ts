import { describe, expect, it } from "vitest";
import * as copy from "../src/copy";
import * as help from "../src/help/pages";

const flatten = (v: unknown): string[] => (typeof v === "string" ? [v] : v && typeof v === "object" ? Object.values(v).flatMap(flatten) : []);

describe("copy (spec 3.6, 3.7)", () => {
  const defaults = [
    ...flatten(copy.plain),
    ...flatten(copy.family),
    ...flatten(copy.lookbackNames),
    copy.disclaimer,
    copy.capsRule("25", 23),
    copy.excludedFund("VXUS", "2025-03-03", "3-year"),
    copy.stressLine("−31%"),
    copy.stressGap(2, 18, "11"),
    copy.staleLine("2026-10-09"),
    copy.rateWaitLine(12),
    copy.uploadNoTicker,
    copy.uploadNoFunds,
    copy.uploadUnreadable,
    copy.uploadTooBig,
    copy.uploadCatalogLoading,
    copy.uploadTwoColumns("shares"),
    copy.uploadBadNumber(3, "BND", "shares", "ten"),
    copy.uploadNegative(3, "BND", "percent"),
    copy.uploadNoTickerOnRow(4),
    copy.uploadTooManyValues(3),
    copy.uploadNoCommonColumn("VTI has only shares; BND has only percent."),
    copy.uploadSkipped(["XYZ", "ABC"]),
    copy.uploadSkipped(["XYZ"]),
    copy.fundsCount(23),
    copy.fundsCount(1),
    copy.fundsCount(5, 3),
    copy.uploadMismatch.percentDollars(2),
    copy.uploadMismatch.dollarsShares(1),
    copy.uploadMismatch.percentShares(3),
    copy.diversificationLine(3.84, 5.1),
  ];
  const helpText = [...flatten(help.helpWords), ...flatten(help.topics), help.stepLine(1)];

  it("default copy holds none of the forbidden words", () => {
    expect(defaults.length).toBeGreaterThan(50);
    for (const word of copy.forbiddenDefault) {
      const re = new RegExp(`\\b${word.replace(/ /g, "\\s+")}\\b`, "i");
      for (const text of defaults) expect(re.test(text), `"${word}" in "${text}"`).toBe(false);
    }
  });

  it("default copy has no account words (the site has no accounts)", () => {
    // the tester login's two strings render only while the login is on (otp-login spec 8)
    const loginOnly: string[] = [copy.plain.signOut, copy.plain.shareLogin];
    const visible = defaults.filter((text) => !loginOnly.includes(text));
    expect(defaults.length - visible.length).toBe(loginOnly.length);
    for (const word of ["login", "sign in", "password"]) {
      const re = new RegExp(`\\b${word.replace(/ /g, "\\s+")}\\b`, "i");
      for (const text of visible) expect(re.test(text), `"${word}" in "${text}"`).toBe(false);
    }
  });

  it("the intro and Help hold no forbidden or account word, no advice and no example split", () => {
    expect(helpText.length).toBeGreaterThan(60);
    for (const word of [...copy.forbiddenDefault, "login", "sign in", "password", "optimized"]) {
      const re = new RegExp(`\\b${word.replace(/ /g, "\\s+")}\\b`, "i");
      for (const text of helpText) expect(re.test(text), `"${word}" in "${text}"`).toBe(false);
    }
    // a visitor could take an example split as the right one
    for (const text of helpText) expect(text).not.toMatch(/\d+\s*%/);
    for (const name of copy.family.links) expect(helpText.join(" ")).not.toContain(name.name);
  });

  it("the intro says what an allocation is, and names buttons as the page names them", () => {
    expect(help.welcome.blocks).toContainEqual({ p: copy.plain.advice });
    expect(flatten(help.welcome).join(" ")).toContain("**allocation**: how your money is split between investments, such as stocks and bonds");
    const bold = new Set(helpText.flatMap((text) => [...text.matchAll(/\*\*(.+?)\*\*/g)].map((m) => m[1])));
    const { chips, fundsEmpty, fundsRecalculate, fundsTemplate, fundsUpload, currentMix, selectedMix, rangeLow, rangeTypical, rangeHigh } = copy.plain;
    for (const name of [chips.stress, chips.trades, chips.settings, fundsEmpty, fundsRecalculate, fundsTemplate, fundsUpload, currentMix, selectedMix, rangeLow, rangeTypical, rangeHigh]) {
      expect(bold.has(name), name).toBe(true);
    }
    expect(helpText).toContain(`Open ${chips.funds}`);
    expect(helpText).toContain(`Show ${chips.stress}`);
  });

  it("carries the owner's diversification text exactly", () => {
    const fold = help.steps[1].blocks.find((b) => "fold" in b);
    expect(fold).toEqual({
      fold: "Does more diversification protect me?",
      blocks: [
        { p: "Sometimes. Move the Diversification slider and watch the Stress tests: some crises get better and others get worse, because each crisis hits different investments." },
        { p: "In our research, these differences roughly evened out. At the same level of risk, more diversified mixes did not lose less on average. We tested 19 holdings with history back to 2003, so your portfolio will differ." },
        { p: "If the losses look too big for you, try lowering the risk slider first." },
      ],
    });
  });

  it("carries the tester login's copy verbatim, and the preview hint unchanged", () => {
    expect(copy.plain.signOut).toBe("Sign out");
    expect(copy.plain.shareLogin).toBe("PortfolioSight is in private testing: the link opens for invited testers after they sign in.");
    expect(copy.plain.sharePreview).toBe("PortfolioSight is in private preview: the link opens for invited testers only until the site is public.");
  });

  it("the forbidden-word check is live", () => {
    expect(copy.forbiddenDefault.length).toBeGreaterThan(5);
    for (const word of copy.forbiddenDefault) {
      const re = new RegExp(`\\b${word.replace(/ /g, "\\s+")}\\b`, "i");
      expect(re.test(`a line with ${word.toUpperCase()} in it`), word).toBe(true);
    }
  });

  it("'bets' is in default copy only as 'independent bets', the figure that replaced the grade words (owner direction 2026-11-11)", () => {
    expect(defaults.filter((text) => /\bbets\b/i.test(text)).length).toBeGreaterThan(0);
    for (const text of defaults) expect(/\bbets\b/i.test(text.replace(/independent bets/gi, "")), `"bets" in "${text}"`).toBe(false);
  });

  it("holds no grade word for diversification and never names an Optimized mix", () => {
    const everything = [...defaults, ...flatten(copy.technical)];
    for (const text of everything) {
      expect(text, text).not.toMatch(/optimi[sz]ed/i);
      expect(text, text).not.toMatch(/\b(Average|Fair|Poor)\b/);
      expect(text, text).not.toMatch(/diversification word/i);
    }
    // "Good" is left only as the label of the one-year range's top figure
    expect(everything.filter((text) => /\bGood\b/.test(text))).toEqual(["Good"]);
    expect(copy.plain.rangeHigh).toBe("Good");
    expect(Object.keys(copy.plain)).not.toContain("words");
    expect(Object.keys(copy.plain)).not.toContain("optimized");
  });

  it("carries the plain strings of the table verbatim", () => {
    expect(copy.plain.xAxis).toBe("Risk: how much it bounces around in a year");
    expect(copy.plain.yAxis).toBe("Expected return per year");
    expect(copy.plain.heatLegend).toBe("How spread out the risk is");
    expect(copy.plain.riskSlider).toBe("Best-return mix at this risk");
    expect(copy.plain.resultStrip).toBe("Selected mix");
    expect(copy.plain.divMoreReturn).toBe("More return");
    expect(copy.plain.divMoreDiversified).toBe("More diversified");
    expect(copy.plain.divBestReturn).toBe("Best-return mix");
    expect(Object.keys(copy.plain), "no button back to a named mix").not.toContain("resetDiv");
    expect([copy.plain.heatLess, copy.plain.heatMore]).toEqual(["Less", "More"]);
    expect(copy.plain.noLimits).toBe("No limits");
    expect(copy.lookbackLine.nolimits).toBe("No allocation limits");
    expect(copy.plain.noAllocationLimits).toBe("No allocation limits");
    // owner direction 2026-11-15: the Settings checkbox for that line
    expect(copy.plain.showNoLimitsLine).toBe('Show the "No allocation limits" line');
    expect(copy.plain.noLimitsLineNothing).toBe("Nothing to show: your limits do not change the best-return line.");
    expect([copy.plain.rangeLow, copy.plain.rangeTypical, copy.plain.rangeHigh]).toEqual(["Bad", "Typical", "Good"]);
    expect([copy.plain.riskBad, copy.plain.riskTypical, copy.plain.resultStripSuffix]).toEqual(["Bad year", "Typical year", "over one year"]);
    expect(copy.plain.frontier).toBe("Best return at each level of risk");
    expect(copy.plain.ghosts).toBe("Same portfolio, different years of history");
    expect(copy.plain.currentMix).toBe("Your starting mix");
    expect(copy.plain.building).toBe("Give us a moment: computing this portfolio (about 30 seconds)");
    expect(copy.plain.advice).toBe("Historical math, not investment advice.");
    expect(copy.capsRule("25", 23)).toBe("No single fund above 25% (portfolio of 23)");
    expect(copy.stressLine("−31%")).toBe("What this mix did: −31% (Selected mix)");
    expect(copy.stressGap(2, 18, "11")).toBe("2 of 18 funds (11% of the mix) didn't exist yet; result is for the rest.");
  });

  it("carries the technical strings behind details", () => {
    expect(copy.technical.xAxis).toBe("Standard deviation of yearly return");
    expect(copy.technical.enbName).toBe("effective number of bets, minimum torsion");
    // owner direction 2026-11-15: the slider's note says the risk is constant, not "at X"
    expect(copy.technical.divSlider).toBe(
      "Walks the mixes that keep the risk constant: every step down gives up return for diversification; the bottom end is the most diversified mix found at that risk",
    );
    // A-PS-48 requires this technical name behind details
    expect(copy.technical.resultStrip).toMatch(/^Estimated central 95% range of the one-year return: .* over 2,000 one-year paths/);
    expect(copy.technical.bellCurve("−9.0%", "+6.0%", "+21.0%")).toBe("Textbook bell-curve figure (normal, μ ± 1.96σ): −9.0% to +21.0% around +6.0%");
    expect(copy.plain.testedOnPastData).toBe("In our tests on past data, more diversification did not result in lower \"Bad\" return than the best return (frontier line) at the same risk.");
    // nothing on the page speaks of six months any more
    const all = JSON.stringify({ plain: copy.plain, technical: { ...copy.technical, bellCurve: "", cellPlace: "" } });
    expect(all).not.toMatch(/six|6 months|six-month/i);
    expect(copy.enbLine("3.8", "5.1")).toBe("spreads risk over the equivalent of 3.8 independent bets; highest found on this portfolio: 5.1");
    expect(copy.diversificationLine(3.84, 5.1)).toBe("This mix spreads risk over the equivalent of 3.8 independent bets; highest found on this portfolio: 5.1.");
  });

  it("carries the compliance copy verbatim", () => {
    expect(copy.disclaimer).toBe(
      "PortfolioSight is an educational tool. All figures are mathematical results computed from historical prices and are hypothetical; past performance does not predict future results. Nothing here is investment, tax or legal advice, and no output is a recommendation to buy or sell anything. PortfolioSight is not registered with the SEC, FINRA or any other regulator. You remain solely responsible for your decisions.",
    );
    expect(copy.family.links.map((l) => l.href)).toEqual([
      "https://option-spread-scanner.ingage-bd0.workers.dev",
      "https://automateintelligence.ai",
      "https://securitysight.ai",
    ]);
  });
});
