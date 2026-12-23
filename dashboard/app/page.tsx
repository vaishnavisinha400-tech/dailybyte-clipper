/**
 * Main dashboard page rendering the 3-Tab Swarm UI
 * (Campaign, Schedule, Manage Campaigns) in the dark/obsidian shell.
 */
import { SwarmTabs } from "@/components/swarm/SwarmTabs";

export default function HomePage() {
  return <SwarmTabs initialTab="campaign" />;
}
