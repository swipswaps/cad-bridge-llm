#!/bin/bash
set -e
echo "🚀 Creating gh-pages branch..."
git checkout --orphan gh-pages 2>/dev/null || git checkout gh-pages
git rm -rf . 2>/dev/null || true
git commit --allow-empty -m "Initial gh-pages"
git push origin gh-pages
git checkout main 2>/dev/null || git checkout master
echo "✅ gh-pages branch created."
echo "🌐 Frontend will be available at:"
echo "   https://swipswaps.github.io/$REPO_NAME/"
