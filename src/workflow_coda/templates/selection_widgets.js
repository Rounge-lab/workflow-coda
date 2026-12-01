/* workflow-coda selector planning.
 *
 * Selection and available axes remain report-wide. Each relevant states
 * record receives a local control using that shared axis and selection.
 *
 * Records use the policy shape plus tabId and optional title.
 * recordIndex identifies the owning states group in the input records.
 *
 * Disabled, empty, and genuinely singleton shared axes have no widget.
 * A locally singleton group still offers a shared multi-value axis.
 * A null tab means tabs are stacked.
 *
 * This helper changes no DOM, URL, records, or policy result.
 */
(function () {
  "use strict";

  function plan(records, result, tabId) {
    var controls = [];

    records.forEach(function (record, index) {
      var dimension = record.dimension;
      var values = result.axes[dimension];

      if (!result.active[index] ||
          record.values.length === 0 ||
          (tabId !== null && record.tabId !== tabId) ||
          result.disabled[dimension] ||
          values.length < 2) {
        return;
      }

      controls.push({
        recordIndex: index,
        dimension: dimension,
        title: record.title === null || record.title === undefined
          ? dimension
          : record.title,
        kind: result.kinds[dimension],
        values: values.slice(),
        selected: result.selections[dimension]
      });
    });

    return controls;
  }

  window.codaSelectionWidgets = Object.freeze({
    plan: plan
  });
})();
