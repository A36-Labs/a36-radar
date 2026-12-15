set -euo pipefail
git add -- seen_articles.json
if ! git diff --cached --quiet -- seen_articles.json; then
  git -c user.name="A36 Radar" -c user.email="actions@users.noreply.github.com" \
    commit -m "Update A36 Radar state" -- seen_articles.json
  git push origin "HEAD:refs/heads/${GITHUB_REF_NAME}"
fi
