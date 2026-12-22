# shellcheck shell=bash
# Sourced after extensions/common.sh by install.sh and uninstall.sh. Text found
# in every copy that releases up to v3.0.0 installed without a record. Frozen.
ext_signature() {
    case "$1" in
        skills/seo-image-gen) echo "via the banana Creative Director pipeline" ;;
        agents/seo-image-gen.md) echo "Match existing claude-seo patterns:" ;;
        *) return 1 ;;
    esac
}
