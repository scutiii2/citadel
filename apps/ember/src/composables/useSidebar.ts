import { computed, ref } from "vue";
import { readStored, writeStored } from "../utils/browser/storage";

const KEY = "ember.sidebar";
const COMPACT_KEY = "ember.sidebar.compact";
// Shared by the header toggle and the sidebar; a per-browser choice that survives blocked storage.
const expanded = ref(readStored(KEY) !== "collapsed");
const compactExpanded = ref(readStored(COMPACT_KEY) === "expanded");

/** The desktop sidebar's folded state: labeled when expanded, icon-only when collapsed. */
export function useSidebar(compact: () => boolean = () => false) {
  const preference = () => compact() ? compactExpanded : expanded;
  return {
    expanded: computed(() => preference().value),
    toggle() {
      const selected = preference();
      selected.value = !selected.value;
      writeStored(compact() ? COMPACT_KEY : KEY, selected.value ? "expanded" : "collapsed");
    },
  };
}
