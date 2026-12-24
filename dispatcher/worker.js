const WORKFLOW_URL =
  "https://api.github.com/repos/A36-Labs/a36-radar/actions/workflows/radar.yml/dispatches";

export default {
  async scheduled(_controller, env) {
    if (!env.GITHUB_TOKEN) {
      console.error("GITHUB_TOKEN is not configured");
      return;
    }

    let response;
    try {
      response = await fetch(WORKFLOW_URL, {
        method: "POST",
        redirect: "manual",
        headers: {
          Accept: "application/vnd.github+json",
          Authorization: `Bearer ${env.GITHUB_TOKEN}`,
          "Content-Type": "application/json",
          "User-Agent": "a36-radar-dispatcher",
          "X-GitHub-Api-Version": "2022-11-28",
        },
        body: JSON.stringify({ ref: "main", inputs: { dry_run: false } }),
      });
    } catch {
      console.error("GitHub workflow dispatch request failed");
      return;
    }

    if (!response.ok) {
      console.error(response.status);
    }
  },
};
