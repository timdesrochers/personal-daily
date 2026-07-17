# Production contract

- Default format: two US Letter portrait pages, intended as one long-edge duplex sheet.
- Output: offline HTML, selectable-text proof PDF, and optional strict 600-dpi one-bit press PDF.
- Display face: Instrument Serif. Body face: Tinos. Source and service text: Helvetica-compatible sans serif.
- Remote resources are forbidden at render time.
- Every content ID is unique lowercase kebab-case.
- Browser QA must report exactly two 816x1056 CSS-pixel pages, loaded fonts, no overflow, no out-of-bounds modules and no duplicate IDs.
- Proof PDF must have two 612x792 point pages with embedded fonts.
- Press PDF must contain exactly two 5100x6600 one-bit grayscale page images and no fonts.
- Final one-bit previews must be visually inspected for hierarchy, clipping, legibility, unintended blank areas and image reproduction.
- Production does not submit a print job. Printing is a separate explicitly authorized action.
