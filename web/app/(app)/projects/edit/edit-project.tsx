"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useState } from "react";

import { ProjectForm } from "@/components/project-form";
import { Show } from "@/components/states";
import { deleteProject, getProject, type Project } from "@/lib/api";
import { useAction, useLoad } from "@/lib/use-load";

/** Adds a project, or changes the one named by `?id=`. */
export function EditProject() {
  const id = useSearchParams().get("id");
  const router = useRouter();
  const back = () => router.push("/projects");
  const cancel = (
    <Link className="button" href="/projects">
      Cancel
    </Link>
  );
  if (id) return <ExistingProject key={id} id={id} onDone={back} />;
  return (
    <>
      <h1>Add a project</h1>
      <ProjectForm submitLabel="Add project" onSaved={back}>
        {cancel}
      </ProjectForm>
    </>
  );
}

function ExistingProject({ id, onDone }: { id: string; onDone: () => void }) {
  const [project, reload] = useLoad(useCallback(() => getProject(id), [id]));
  return (
    <>
      <h1>Change project</h1>
      <Show state={project} what="this project" retry={reload}>
        {(loaded) => (
          <>
            <ProjectForm
              project={loaded}
              submitLabel="Save project"
              onSaved={onDone}
            >
              <Link className="button" href="/projects">
                Cancel
              </Link>
            </ProjectForm>
            <DeleteProject project={loaded} onDone={onDone} />
          </>
        )}
      </Show>
    </>
  );
}

function DeleteProject({
  project,
  onDone,
}: {
  project: Project;
  onDone: () => void;
}) {
  const { busy, error, run } = useAction();
  const [asking, setAsking] = useState(false);
  const remove = async () => {
    if (await run(() => deleteProject(project.id))) onDone();
  };
  return (
    <section aria-labelledby="delete">
      <h2 id="delete">Delete project</h2>
      {asking ? (
        <div role="group" aria-label={`Delete ${project.name}?`}>
          <p>
            Delete “{project.name}” and everything we matched to it? This cannot
            be undone.
          </p>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <div className="actions">
            <button
              type="button"
              className="button danger"
              disabled={busy}
              onClick={remove}
            >
              Delete it
            </button>
            <button
              type="button"
              className="button"
              // The first button was replaced, so the keyboard lands on the safe one.
              autoFocus
              onClick={() => setAsking(false)}
            >
              Keep it
            </button>
          </div>
        </div>
      ) : (
        <button
          type="button"
          className="button danger"
          onClick={() => setAsking(true)}
        >
          Delete project
        </button>
      )}
    </section>
  );
}
