"use client";

import Link from "next/link";

import { Empty, Show } from "@/components/states";
import { getProjects } from "@/lib/api";
import { useLoad } from "@/lib/use-load";

export function ProjectList() {
  const [projects, reload] = useLoad(getProjects);
  return (
    <Show state={projects} what="your projects" retry={reload}>
      {(all) =>
        all.length === 0 ? (
          <Empty title="No projects yet">
            <p>A name, a goal and the main tools are enough to start.</p>
            <Link className="button primary" href="/projects/edit">
              Add a project
            </Link>
          </Empty>
        ) : (
          <>
            <ul className="list">
              {all.map((project) => (
                <li key={project.id}>
                  <div className="grow">
                    <h2>
                      <Link href={`/projects/view?id=${project.id}`}>
                        {project.name}
                      </Link>
                    </h2>
                    <p>{project.goal}</p>
                    <p className="quiet">
                      {project.components
                        .map(({ name, version }) =>
                          version ? `${name} ${version}` : name,
                        )
                        .join(" · ") || "No components listed"}
                    </p>
                  </div>
                </li>
              ))}
            </ul>
            <Link className="button" href="/projects/edit">
              Add a project
            </Link>
          </>
        )
      }
    </Show>
  );
}
