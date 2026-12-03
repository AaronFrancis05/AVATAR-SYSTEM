import { pageMeta } from "@/server/seo";
import { Intro } from "./intro";

export const metadata = pageMeta({
  title: "Get started",
  path: "/start",
  description:
    "An AI avatar that talks with your people in Luganda, Swahili and English, with captions. Lessons, clinic notices, presenters and help desks, built on consent.",
});

export default function StartPage() {
  return <Intro />;
}
