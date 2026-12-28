import type { Metadata } from "next";

import { ProjectList } from "./project-list";

export const metadata: Metadata = { title: "Projects" };

export default function ProjectsPage() {
  return (
    <>
      <h1>Projects</h1>
      <p className="lead">
        Describe what you are building. Your brief then says which changes
        affect it, and how.
      </p>
      <ProjectList />
    </>
  );
}
