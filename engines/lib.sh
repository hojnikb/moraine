# Shared by the scripts in this folder. Engine names are the ones Moraine
# uses in its profiles: llama, bc250, q36, p36.
ENGINES="llama bc250 q36 p36"
TOP=$(cd "$(dirname "$0")/.." && pwd)

die() { echo "${0##*/}: $*" >&2; exit 1; }
engine_pkg() {
	case $1 in
	llama) echo llama-cpp-vulkan ;; bc250) echo llama-cpp-bc250 ;;
	q36) echo quarkstar ;; p36) echo preonstar ;;
	*) die "unknown engine: $1 (one of: $ENGINES)" ;;
	esac
}
engine_url() {
	case $1 in
	llama) echo https://github.com/ggml-org/llama.cpp ;;
	bc250) echo https://github.com/hojnikb/llama.cpp-bc250 ;;
	q36) echo https://github.com/Ninnix/q36 ;;
	p36) echo https://github.com/Trecto34/PreonStar ;;
	esac
}
engine_recipe() { local p; p=$(engine_pkg "$1") || exit 1; echo "$TOP/packages/$p/APKBUILD"; }
var() { sed -n "s/^$2=\([^ ]*\).*/\1/p" "$1" | head -n1; }   # FILE NAME

# What the recipe in packages/ is set to: "version epoch commit"
engine_pinned() {
	local r; r=$(engine_recipe "$1") || exit 1
	case $1 in
	llama) echo "$(var "$r" _tag) $(var "$r" _epoch) $(var "$r" _commit)" ;;
	bc250) echo "rev$(var "$r" _rev) $(var "$r" _epoch) $(var "$r" _forkcommit)" ;;
	*)     echo "$(var "$r" _date)-$(var "$r" _commit | cut -c1-7) $(var "$r" _epoch) $(var "$r" _commit)" ;;
	esac
}
