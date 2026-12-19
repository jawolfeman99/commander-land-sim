/* Runs the sim off the page's main thread so the page stays responsive. */
importScripts("sim.js?v=4");   // same version as index.html

self.onmessage = function (e) {
  var jobs = e.data.jobs, results = [];
  try {
    jobs.forEach(function (job, i) {
      results.push(CommanderSim.run(job, function (done, games) {
        self.postMessage({ progress: (i + done / games) / jobs.length });
      }));
    });
    self.postMessage({ results: results });
  } catch (err) {
    self.postMessage({ error: String(err.message || err) });
  }
};
