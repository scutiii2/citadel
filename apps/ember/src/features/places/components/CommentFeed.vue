<script setup lang="ts">
import { ActionMessage, ConfirmModal } from "@citadel/ui";
import { onBeforeUnmount, onMounted, ref } from "vue";
import CharacterCount from "../../../components/ui/status/CharacterCount.vue";
import StateMessage from "../../../components/ui/status/StateMessage.vue";
import { errorMessage } from "../../../utils/errors";
import { placesClient, type PlaceComment } from "../api/PlacesClient";
import { shrinkPhoto } from "../photo";
import CommentText from "./CommentText.vue";
import PhotoThumb from "./PhotoThumb.vue";

/** The comment feed of one place. Links, URLs and email addresses are just comment text. */
const props = defineProps<{ placeId: string }>();
const MAX_PHOTOS = 6;

const comments = ref<PlaceComment[]>([]);
const state = ref<"loading" | "ready" | "error">("loading");
const error = ref("");
const busy = ref(false);
const text = ref("");
const files = ref<File[]>([]);
const editing = ref<{ id: string; text: string }>();
const confirming = ref<{ title: string; message: string; label: string; run: () => Promise<unknown> }>();
let alive = true;
onBeforeUnmount(() => { alive = false; });

async function load(): Promise<void> {
  try {
    const found = await placesClient.comments(props.placeId);
    if (!alive) return;
    comments.value = found;
    state.value = "ready";
  } catch (err) {
    if (!alive) return;
    error.value = errorMessage(err);
    state.value = "error";
  }
}
onMounted(load);

function choose(list: FileList | null | undefined): void {
  const images = [...(list ?? [])].filter((f) => f.type.startsWith("image/"));
  error.value = files.value.length + images.length > MAX_PHOTOS ? `A comment holds at most ${MAX_PHOTOS} photos.` : "";
  files.value = [...files.value, ...images].slice(0, MAX_PHOTOS);
}

function picked(event: Event): void {
  const input = event.target as HTMLInputElement;
  choose(input.files);
  input.value = "";
}

function pasted(event: ClipboardEvent): void {
  if (!event.clipboardData?.files.length) return;
  event.preventDefault();
  choose(event.clipboardData.files);
}

async function post(): Promise<void> {
  const body = text.value.trim();
  const chosen = files.value;
  if (busy.value || (!body && !chosen.length)) return;
  busy.value = true;
  error.value = "";
  try {
    const comment = await placesClient.addComment(props.placeId, body);
    text.value = "";
    files.value = [];
    const failed: string[] = [];
    let reason = "";
    for (const file of chosen) {
      try {
        await placesClient.addPhoto(props.placeId, comment.id, await shrinkPhoto(file));
      } catch (err) {
        failed.push(file.name);
        reason = errorMessage(err);
      }
    }
    // An empty comment that got no photo says nothing.
    if (!body && failed.length === chosen.length) {
      await placesClient.deleteComment(props.placeId, comment.id);
      files.value = chosen;
    }
    await load();
    if (failed.length) error.value = `Could not add ${failed.join(", ")}: ${reason}`;
  } catch (err) {
    error.value = errorMessage(err);
  } finally {
    busy.value = false;
  }
}

async function change(work: () => Promise<unknown>): Promise<boolean> {
  if (busy.value) return false;
  busy.value = true;
  error.value = "";
  try {
    await work();
    await load();
    return true;
  } catch (err) {
    error.value = errorMessage(err);
    return false;
  } finally {
    busy.value = false;
  }
}

async function saveEdit(): Promise<void> {
  const draft = editing.value;
  if (draft && await change(() => placesClient.editComment(props.placeId, draft.id, draft.text.trim()))) editing.value = undefined;
}

function askDelete(comment: PlaceComment): void {
  confirming.value = {
    title: "Delete comment?", message: "The comment and its photos are deleted.", label: "Delete comment",
    run: () => change(() => placesClient.deleteComment(props.placeId, comment.id)),
  };
}

function askDeletePhoto(comment: PlaceComment, photoId: string): void {
  confirming.value = {
    title: "Delete photo?", message: "The photo is deleted.", label: "Delete photo",
    run: () => change(() => placesClient.deletePhoto(props.placeId, comment.id, photoId)),
  };
}

function confirm(): void {
  const pending = confirming.value;
  confirming.value = undefined;
  void pending?.run();
}

const when = (iso: string) => new Date(iso).toLocaleString();
</script>

<template>
  <section class="places-section" aria-label="Comments">
    <h4 class="places-heading">Comments</h4>
    <form class="places-panel" @submit.prevent="post" @dragover.prevent @drop.prevent="choose($event.dataTransfer?.files)">
      <label class="places-field">New comment
        <textarea v-model="text" rows="3" maxlength="5000" placeholder="Notes, links, email addresses…" data-test="comment" @paste="pasted" />
      </label>
      <label class="places-field">Photos (up to {{ MAX_PHOTOS }})
        <input type="file" accept="image/jpeg,image/png,image/webp" multiple data-test="photos" @change="picked" />
      </label>
      <ul v-if="files.length" class="places-list" aria-label="Chosen photos">
        <li v-for="(file, index) in files" :key="index">
          <span class="places-what">{{ file.name }}</span>
          <button type="button" class="link-btn" :aria-label="`Remove ${file.name}`" :disabled="busy" @click="files = files.filter((_, i) => i !== index)">Remove</button>
        </li>
      </ul>
      <ActionMessage v-if="error && state !== 'error'" kind="error" :text="error" />
      <div class="places-row places-end">
        <CharacterCount :length="text.length" :max="5000" />
        <button type="submit" class="pill-btn primary" :aria-busy="busy" :disabled="busy || (!text.trim() && !files.length)">Post comment</button>
      </div>
    </form>

    <StateMessage v-if="state === 'loading'" kind="loading">Loading comments …</StateMessage>
    <StateMessage v-else-if="state === 'error'" kind="error" @retry="load">Could not load comments: {{ error }}</StateMessage>
    <p v-else-if="!comments.length" class="places-muted">No comments yet.</p>
    <ul v-else class="places-list">
      <li v-for="comment in comments" :key="comment.id" class="comment">
        <span class="places-muted">{{ when(comment.created_at) }}</span>
        <form v-if="editing?.id === comment.id" class="places-panel" @submit.prevent="saveEdit">
          <label class="places-field">Edit comment <textarea v-model="editing.text" rows="3" maxlength="5000" /></label>
          <div class="places-row places-end">
            <button type="button" class="pill-btn ghost" @click="editing = undefined">Cancel</button>
            <button type="submit" class="pill-btn primary" :disabled="busy">Save</button>
          </div>
        </form>
        <CommentText v-else-if="comment.text" :text="comment.text" />
        <div v-if="comment.photos.length" class="places-row photos">
          <PhotoThumb
            v-for="(photo, index) in comment.photos" :key="photo.id" :path="placesClient.photoPath(placeId, comment.id, photo.id)"
            :name="`Photo ${index + 1} of comment`" @remove="askDeletePhoto(comment, photo.id)"
          />
        </div>
        <div class="places-row places-end">
          <button type="button" class="link-btn" :disabled="busy" @click="editing = { id: comment.id, text: comment.text }">Edit</button>
          <button type="button" class="link-btn danger" :disabled="busy" @click="askDelete(comment)">Delete</button>
        </div>
      </li>
    </ul>
  </section>
  <ConfirmModal
    :open="!!confirming" :title="confirming?.title ?? ''" :message="confirming?.message ?? ''"
    :confirm-label="confirming?.label" danger @confirm="confirm" @close="confirming = undefined"
  />
</template>

<style scoped>
.places-list > li.comment { flex-direction: column; align-items: stretch; }
.photos { gap: 14px; padding-top: 8px; }
</style>
