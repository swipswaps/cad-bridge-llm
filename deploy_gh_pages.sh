#!/bin/bash
# ============================================================================
# deploy_gh_pages.sh – force-deploy frontend to gh-pages,
# enable GitHub Pages via API, monitor, and open browser.
#
# Banned: sed, set -e
# ============================================================================

log_result() {
    local operation="$1" success="$2" detail="$3"
    local ts status
    ts=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    status="FAILURE"; [ "$success" = "true" ] && status="SUCCESS"
    echo "[$ts] [$status] $operation: $detail" >&2
}

# --- Check we are in a git repo --------------------------------------------
if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    log_result "git_check" "false" "Not inside a Git repository. Run this script from cad-bridge-llm."
    exit 1
fi
log_result "git_check" "true" "Inside Git repository"

# --- Save current branch ---------------------------------------------------
CURRENT_BRANCH=$(git branch --show-current 2>/dev/null || echo "unknown")
log_result "current_branch" "true" "Current branch: $CURRENT_BRANCH"

# --- Overwrite gh-pages with frontend content ------------------------------
log_result "branch_switch" "true" "Checking out gh-pages (orphan if needed)"
git checkout --orphan gh-pages 2>/dev/null || git checkout gh-pages
if [ $? -ne 0 ]; then
    log_result "branch_switch" "false" "Failed to switch to gh-pages"
    exit 1
fi

log_result "clean_worktree" "true" "Removing all tracked files from gh-pages"
git rm -rf . 2>/dev/null || true

if [ -d frontend ]; then
    log_result "copy_frontend" "true" "Copying frontend/ content to root"
    cp -r frontend/* . 2>/dev/null || { log_result "copy_frontend" "false" "Failed to copy frontend"; exit 1; }
else
    log_result "copy_frontend" "false" "frontend/ directory not found – nothing to deploy"
    exit 1
fi

log_result "add_commit" "true" "Adding and committing frontend"
git add .
git commit -m "Deploy frontend - $(date -u +%Y-%m-%d_%H:%M:%S)" 2>/dev/null
COMMIT_RC=$?
if [ $COMMIT_RC -ne 0 ]; then
    log_result "add_commit" "false" "Nothing to commit? (rc=$COMMIT_RC)"
    # Continue even if nothing to commit – might already be deployed
fi

log_result "push_force" "true" "Force-pushing gh-pages to origin"
git push -f origin gh-pages
PUSH_RC=$?
if [ $PUSH_RC -ne 0 ]; then
    log_result "push_force" "false" "Force push failed (rc=$PUSH_RC)"
    exit 1
fi

# --- Switch back to original branch ----------------------------------------
git checkout "$CURRENT_BRANCH" 2>/dev/null || git checkout main 2>/dev/null || git checkout master 2>/dev/null
log_result "back_to_main" "true" "Switched back to $CURRENT_BRANCH"

# --- Enable GitHub Pages via API (idempotent) -----------------------------
log_result "enable_pages" "true" "Ensuring Pages is enabled with source=gh-pages"
gh api repos/swipswaps/cad-bridge-llm/pages --method POST -f source[branch]=gh-pages -f source[path]=/ 2>/dev/null || log_result "enable_pages" "true" "Pages already enabled or updated"

# --- Monitor deployment with gh api ---------------------------------------
PAGES_URL="https://swipswaps.github.io/cad-bridge-llm/"
log_result "monitor_start" "true" "Waiting for Pages build to finish (pings every 10s)"

while true; do
    STATUS=$(gh api repos/swipswaps/cad-bridge-llm/pages/builds --jq '.[0].status' 2>/dev/null || echo "null")
    if [ "$STATUS" = "built" ] || [ "$STATUS" = "success" ]; then
        log_result "deployment_success" "true" "Build finished! Opening $PAGES_URL"
        xdg-open "$PAGES_URL" 2>/dev/null || echo "Open manually: $PAGES_URL"
        break
    elif [ "$STATUS" = "building" ] || [ "$STATUS" = "pending" ] || [ "$STATUS" = "null" ]; then
        log_result "deployment_wait" "true" "Status: ${STATUS:-waiting for first build} – still building..."
    else
        log_result "deployment_unexpected" "false" "Unexpected status: $STATUS – opening manually anyway"
        xdg-open "$PAGES_URL" 2>/dev/null || echo "Open manually: $PAGES_URL"
        break
    fi
    sleep 10
done

log_result "script_end" "true" "Done."
