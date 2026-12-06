// Owner: A. Human-readable names for taxonomy IDs in student-facing views, from the existing
// read-only concept endpoints (no new API). IDs stay visible in the Inspector.
"use client";

import { useCallback, useEffect, useState } from "react";
import { fetchJson } from "./api";
import type { components } from "./api-types";

type ConceptOut = components["schemas"]["ConceptOut"];
type ConceptDetail = components["schemas"]["ConceptDetail"];

/** Fallback when a name is not loaded (yet): "llm.sdpa.scaling_for_efficiency" -> "Scaling for efficiency". */
export function humanize(id: string): string {
  const tail = id.split(".").pop() ?? id;
  const s = tail.replace(/_/g, " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}

export function useCourseNames(courseId: string) {
  const [concepts, setConcepts] = useState<Record<string, string>>({});
  const [misconceptions, setMisconceptions] = useState<Record<string, string>>({});
  const [loaded, setLoaded] = useState<Record<string, boolean>>({});

  useEffect(() => {
    let live = true;
    fetchJson<ConceptOut[]>(`/api/v1/courses/${encodeURIComponent(courseId)}/concepts`)
      .then((list) => live && setConcepts(Object.fromEntries((list ?? []).map((c) => [c.concept_id, c.name]))))
      .catch(() => undefined); // names are cosmetic: fall back to humanize()
    return () => {
      live = false;
    };
  }, [courseId]);

  /** Load the misconception names of one concept (ConceptDetail.misconceptions). */
  const loadConcept = useCallback(
    async (conceptId: string | null | undefined) => {
      if (!conceptId || loaded[conceptId]) return;
      setLoaded((l) => ({ ...l, [conceptId]: true }));
      try {
        const d = await fetchJson<ConceptDetail>(`/api/v1/concepts/${encodeURIComponent(conceptId)}`);
        setMisconceptions((m) => ({ ...m, ...Object.fromEntries(d.misconceptions.map((x) => [x.misconception_id, x.name])) }));
      } catch {
        // cosmetic only
      }
    },
    [loaded],
  );

  const concept = useCallback((id: string | null | undefined) => (id ? concepts[id] ?? humanize(id) : "—"), [concepts]);
  const misconception = useCallback(
    (id: string | null | undefined) => (id ? misconceptions[id] ?? humanize(id) : "—"),
    [misconceptions],
  );
  return { concept, misconception, loadConcept };
}
