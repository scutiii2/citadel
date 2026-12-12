<script setup lang="ts">
import { ActionMessage, ConfirmModal, PanelHelp, RecordDrawer, ToggleSwitch } from "@citadel/ui";
import { computed, onMounted, ref } from "vue";
import { serviceRoutesClient, type ServiceRoute, type ServiceRouteFields } from "../../api/ServiceRoutesClient";
import { errorMessage } from "../../utils/errors";
import "@citadel/ui/admin.css";

/** Web UIs of other services, opened by logged-in accounts through portcullis. A row opens one route in a drawer. */
const routes = ref<ServiceRoute[]>([]);
const permissions = ref<string[]>([]);
const loading = ref(true);
const listError = ref("");
const open = ref(false);
const editingId = ref<number | null>(null);
const draft = ref<ServiceRouteFields>({ slug: "", name: "", target: "", permission: "", enabled: true, rewrite_paths: false });
const saving = ref(false);
const saveError = ref("");
const pendingDelete = ref<ServiceRoute | null>(null);
const deleting = ref(false);

const canSave = computed(() => !saving.value && draft.value.slug.trim() !== "" && draft.value.name.trim() !== "" && draft.value.target.trim() !== "");

async function load(): Promise<void> {
  listError.value = "";
  loading.value = true;
  try {
    const result = await serviceRoutesClient.list();
    routes.value = result.routes;
    permissions.value = result.permissions;
  } catch (err) {
    listError.value = errorMessage(err);
  } finally {
    loading.value = false;
  }
}

function openDrawer(route?: ServiceRoute): void {
  editingId.value = route?.id ?? null;
  draft.value = route
    ? { slug: route.slug, name: route.name, target: route.target, permission: route.permission, enabled: route.enabled, rewrite_paths: route.rewrite_paths }
    : { slug: "", name: "", target: "http://host.docker.internal:", permission: "", enabled: true, rewrite_paths: false };
  saveError.value = "";
  open.value = true;
}

async function save(): Promise<void> {
  if (!canSave.value) return;
  saving.value = true;
  saveError.value = "";
  try {
    const fields = { ...draft.value, slug: draft.value.slug.trim(), name: draft.value.name.trim(), target: draft.value.target.trim() };
    if (editingId.value === null) await serviceRoutesClient.create(fields);
    else await serviceRoutesClient.update(editingId.value, fields);
    open.value = false;
    await load();
  } catch (err) {
    saveError.value = errorMessage(err);
  } finally {
    saving.value = false;
  }
}

async function confirmDelete(): Promise<void> {
  const route = pendingDelete.value;
  if (!route) return;
  deleting.value = true;
  try {
    await serviceRoutesClient.remove(route.id);
    open.value = false;
    await load();
  } catch (err) {
    saveError.value = errorMessage(err);
  } finally {
    deleting.value = false;
    pendingDelete.value = null;
  }
}

defineExpose({ openDrawer });
onMounted(load);
</script>

<template>
  <div class="service-routes-panel admin-panel">
    <section class="admin-panel-card" aria-labelledby="service-routes-title">
      <header class="admin-panel-head">
        <h2 id="service-routes-title">Service routes</h2>
        <div class="admin-panel-tools">
          <PanelHelp title="Service routes">
            <p>Opens the web page of another service on this server at <code>/s/&lt;path name&gt;/</code> on the Ember address. Portcullis checks the login first, and the browser's cookies never reach the service.</p>
            <p>Only pages that work under a path prefix are supported. A page that links to <code>/assets/...</code> from the site root will not load, and WebSockets are not relayed.</p>
          </PanelHelp>
          <button type="button" class="admin-icon accent" data-test="add-route" aria-label="Add route" title="Add route" @click="openDrawer()"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg></button>
        </div>
      </header>
      <ActionMessage v-if="listError" kind="error" :text="listError" class="admin-panel-text"><button type="button" class="chip" @click="load">Retry</button></ActionMessage>
      <p v-else-if="loading" class="admin-panel-text muted" role="status">Loading routes…</p>
      <p v-else-if="!routes.length" class="admin-panel-text muted">No routes yet.</p>
      <div v-else class="admin-table-scroll" tabindex="0" role="region" aria-labelledby="service-routes-title">
        <table class="admin-records">
          <thead><tr><th scope="col">Name</th><th scope="col">Path</th><th scope="col">Target</th><th scope="col">Who</th><th scope="col">State</th></tr></thead>
          <tbody>
            <tr v-for="r in routes" :key="r.id" data-test="route">
              <th scope="row"><button type="button" class="admin-row-button" aria-haspopup="dialog" @click="openDrawer(r)">{{ r.name }}</button></th>
              <td><a :href="r.url" target="_blank" rel="noopener">/s/{{ r.slug }}/</a></td>
              <td>{{ r.target }}</td>
              <td>{{ r.permission || "Any account" }}</td>
              <td>{{ r.enabled ? "On" : "Off" }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <RecordDrawer :open="open" :title="editingId === null ? 'Add route' : 'Edit route'" :busy="saving" @close="open = false">
      <form id="route-form" class="admin-editor" @submit.prevent="save">
        <label for="route-name">Name</label>
        <input id="route-name" v-model="draft.name" required maxlength="60" :disabled="saving" />
        <label for="route-slug">Path name</label>
        <input id="route-slug" v-model="draft.slug" required maxlength="32" pattern="[a-z0-9\-]+" :disabled="saving" />
        <p class="muted">Opens at /api/svc/{{ draft.slug || "…" }}/</p>
        <label for="route-target">Target</label>
        <input id="route-target" v-model="draft.target" required type="url" :disabled="saving" />
        <p class="muted">Address of the service as Portcullis reaches it, with no path. Use host.docker.internal for a service published on this server.</p>
        <label for="route-permission">Who may open it</label>
        <select id="route-permission" v-model="draft.permission" :disabled="saving">
          <option value="">Any verified account</option>
          <option v-for="p in permissions" :key="p" :value="p">{{ p }}</option>
        </select>
        <ToggleSwitch :checked="draft.enabled" :disabled="saving" @change="draft.enabled = ($event.target as HTMLInputElement).checked">Enabled</ToggleSwitch>
        <ToggleSwitch :checked="draft.rewrite_paths" :disabled="saving" @change="draft.rewrite_paths = ($event.target as HTMLInputElement).checked">Fix page paths</ToggleSwitch>
        <p class="muted">For pages that load scripts and styles from the site root (<code>/assets/...</code>). Rewrites those links in the page's HTML to this route. Links built by scripts, such as API calls, are not changed, so such a page may still not work.</p>
        <ActionMessage v-if="saveError" kind="error" :text="saveError" />
      </form>
      <template #footer>
        <button v-if="editingId !== null" type="button" class="danger" :disabled="saving" @click="pendingDelete = routes.find((r) => r.id === editingId) ?? null">Delete</button>
        <button type="button" class="chip" :disabled="saving" @click="open = false">Close</button>
        <button type="submit" form="route-form" class="primary" :disabled="!canSave" :aria-busy="saving">Save</button>
      </template>
    </RecordDrawer>

    <ConfirmModal :open="pendingDelete !== null" title="Delete route" :message="`Delete ${pendingDelete?.name ?? 'this route'}? Its path stops working.`" confirm-label="Delete" danger :busy="deleting" @confirm="confirmDelete" @close="pendingDelete = null" />
  </div>
</template>

<style scoped>
.service-routes-panel { min-width: 0; }
.admin-editor { max-width: none; }
</style>
