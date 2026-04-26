#!/bin/bash
# =============================================================================
# Lint: detect SQLAlchemy text() parameter/cast collisions
#
# Pattern :param::type causes asyncpg syntax errors because SQLAlchemy
# can't distinguish the named parameter from the PostgreSQL :: cast.
# Use CAST(:param AS type) instead.
#
# Run: bash scripts/lint-sql-casts.sh
# Returns: exit 0 if clean, exit 1 if violations found
# =============================================================================

VIOLATIONS=0

# Search Python files for :word::word patterns inside strings (likely SQL)
# Excludes literal casts like 'draft'::type which are safe
while IFS= read -r match; do
    # Skip literal string casts (preceded by a quote)
    if echo "$match" | grep -qE "'[^']*'::[a-z]"; then
        continue
    fi
    echo "VIOLATION: $match"
    VIOLATIONS=$((VIOLATIONS + 1))
done < <(grep -rn ':[a-z_]\+::[a-z]' services/ packages/ --include='*.py' 2>/dev/null | grep -v '__pycache__' | grep -v '.pyc')

if [ "$VIOLATIONS" -gt 0 ]; then
    echo ""
    echo "Found $VIOLATIONS potential :param::type collision(s)."
    echo "Fix: Replace :param::type with CAST(:param AS type)"
    exit 1
else
    echo "No :param::type collisions found."
    exit 0
fi
