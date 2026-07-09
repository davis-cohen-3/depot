#!/bin/bash
# Pre-commit hook for Conductor workspaces
# - Blocks commits containing logs/ or plans/ files
# - Runs linters (quick mode)
# - Warns about files not mentioned in implementation_plan.md or progress_log.md

set -e

# Colors for output
RED='\033[0;31m'
YELLOW='\033[0;33m'
GREEN='\033[0;32m'
NC='\033[0m' # No Color

# Find project root (handle both regular repos and worktrees)
if [ -f ".git" ]; then
    # Worktree - .git is a file
    PROJECT_ROOT="$(pwd)"
else
    PROJECT_ROOT="$(git rev-parse --show-toplevel)"
fi

# Get list of staged files
STAGED_FILES=$(git diff --cached --name-only --diff-filter=ACM)

if [ -z "$STAGED_FILES" ]; then
    exit 0
fi

# =============================================================================
# CHECK 1: Block logs/ and plans/ files
# =============================================================================
BLOCKED_FILES=""
for file in $STAGED_FILES; do
    if [[ "$file" == logs/* ]] || [[ "$file" == plans/* ]]; then
        BLOCKED_FILES="$BLOCKED_FILES\n  - $file"
    fi
done

if [ -n "$BLOCKED_FILES" ]; then
    echo -e "${RED}COMMIT BLOCKED: Conductor workspace files detected${NC}"
    echo ""
    echo "The following files should not be committed:"
    echo -e "$BLOCKED_FILES"
    echo ""
    echo "These files are for local Conductor workspace use only."
    echo "To unstage them: git reset HEAD logs/ plans/"
    echo ""
    exit 1
fi

# =============================================================================
# CHECK 2: Run linters (quick mode)
# =============================================================================
LINTER_SCRIPT="$PROJECT_ROOT/scripts/run_all_linters.sh"

if [ -f "$LINTER_SCRIPT" ]; then
    echo -e "${GREEN}Running linters...${NC}"
    echo ""

    if ! "$LINTER_SCRIPT" --quick; then
        echo ""
        echo -e "${RED}COMMIT BLOCKED: Linter checks failed${NC}"
        echo ""
        echo "Fix the issues above and try again."
        echo "To auto-fix some issues: ./scripts/run_all_linters.sh --fix"
        echo ""
        exit 1
    fi
    echo ""
fi

# =============================================================================
# CHECK 3: Warn about undocumented files (soft warning)
# =============================================================================
IMPL_PLAN="plans/implementation_plan.md"
PROGRESS_LOG="plans/progress_log.md"

# Skip this check if plans files don't exist
if [ ! -f "$IMPL_PLAN" ] && [ ! -f "$PROGRESS_LOG" ]; then
    exit 0
fi

# Build list of documented files from implementation_plan.md and progress_log.md
DOCUMENTED_PATTERNS=""
if [ -f "$IMPL_PLAN" ]; then
    # Extract file paths mentioned in the plan (looks for paths with extensions or directories)
    DOCUMENTED_PATTERNS="$DOCUMENTED_PATTERNS $(grep -oE '[a-zA-Z0-9_/.-]+\.(py|ts|tsx|js|jsx|sh|sql|md|json|yaml|yml)' "$IMPL_PLAN" 2>/dev/null || true)"
    DOCUMENTED_PATTERNS="$DOCUMENTED_PATTERNS $(grep -oE 'src/[a-zA-Z0-9_/.-]+' "$IMPL_PLAN" 2>/dev/null || true)"
    DOCUMENTED_PATTERNS="$DOCUMENTED_PATTERNS $(grep -oE 'tests/[a-zA-Z0-9_/.-]+' "$IMPL_PLAN" 2>/dev/null || true)"
    DOCUMENTED_PATTERNS="$DOCUMENTED_PATTERNS $(grep -oE 'frontend/[a-zA-Z0-9_/.-]+' "$IMPL_PLAN" 2>/dev/null || true)"
    DOCUMENTED_PATTERNS="$DOCUMENTED_PATTERNS $(grep -oE 'scripts/[a-zA-Z0-9_/.-]+' "$IMPL_PLAN" 2>/dev/null || true)"
    DOCUMENTED_PATTERNS="$DOCUMENTED_PATTERNS $(grep -oE 'conductor/[a-zA-Z0-9_/.-]+' "$IMPL_PLAN" 2>/dev/null || true)"
fi
if [ -f "$PROGRESS_LOG" ]; then
    DOCUMENTED_PATTERNS="$DOCUMENTED_PATTERNS $(grep -oE '[a-zA-Z0-9_/.-]+\.(py|ts|tsx|js|jsx|sh|sql|md|json|yaml|yml)' "$PROGRESS_LOG" 2>/dev/null || true)"
    DOCUMENTED_PATTERNS="$DOCUMENTED_PATTERNS $(grep -oE 'src/[a-zA-Z0-9_/.-]+' "$PROGRESS_LOG" 2>/dev/null || true)"
    DOCUMENTED_PATTERNS="$DOCUMENTED_PATTERNS $(grep -oE 'tests/[a-zA-Z0-9_/.-]+' "$PROGRESS_LOG" 2>/dev/null || true)"
    DOCUMENTED_PATTERNS="$DOCUMENTED_PATTERNS $(grep -oE 'frontend/[a-zA-Z0-9_/.-]+' "$PROGRESS_LOG" 2>/dev/null || true)"
    DOCUMENTED_PATTERNS="$DOCUMENTED_PATTERNS $(grep -oE 'scripts/[a-zA-Z0-9_/.-]+' "$PROGRESS_LOG" 2>/dev/null || true)"
    DOCUMENTED_PATTERNS="$DOCUMENTED_PATTERNS $(grep -oE 'conductor/[a-zA-Z0-9_/.-]+' "$PROGRESS_LOG" 2>/dev/null || true)"
fi

# Check each staged file
UNDOCUMENTED_FILES=""
for file in $STAGED_FILES; do
    # Skip common files that don't need documentation
    if [[ "$file" == ".gitignore" ]] || \
       [[ "$file" == "package-lock.json" ]] || \
       [[ "$file" == "requirements.txt" ]] || \
       [[ "$file" == "*.lock" ]]; then
        continue
    fi

    # Check if file (or its directory) is mentioned
    FOUND=false
    for pattern in $DOCUMENTED_PATTERNS; do
        if [[ "$file" == *"$pattern"* ]] || [[ "$pattern" == *"$file"* ]]; then
            FOUND=true
            break
        fi
    done

    if [ "$FOUND" = false ]; then
        UNDOCUMENTED_FILES="$UNDOCUMENTED_FILES\n  - $file"
    fi
done

if [ -n "$UNDOCUMENTED_FILES" ]; then
    echo -e "${YELLOW}WARNING: Some files are not documented in your plan${NC}"
    echo ""
    echo "The following staged files are not mentioned in:"
    echo "  - plans/implementation_plan.md"
    echo "  - plans/progress_log.md"
    echo ""
    echo -e "$UNDOCUMENTED_FILES"
    echo ""
    echo "Consider documenting these changes before committing."
    echo "(This is a warning only - commit will proceed)"
    echo ""
fi

exit 0
