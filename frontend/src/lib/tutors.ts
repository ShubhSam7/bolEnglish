/**
 * The tutors a learner can talk to. Ids match backend/app/tutors.py, which maps each to an ElevenLabs voice;
 * the look of each portrait lives here (components/TutorAvatar.tsx draws it).
 */

export interface TutorLook {
  backdrop: string;
  skin: string;
  hair: string;
  top: string;
  /** Hair shape and extras for the illustration. */
  style: "long" | "bob" | "short" | "grey";
  glasses?: boolean;
}

export interface Tutor {
  id: string;
  name: string;
  accent: string;
  blurb: string;
  look: TutorLook;
}

export const TUTORS: Tutor[] = [
  {
    id: "avani", name: "Avani", accent: "Indian English", blurb: "Warm and patient. Great for everyday talk.",
    look: { backdrop: "#F3D9C4", skin: "#B9805B", hair: "#22160F", top: "#1F6F6B", style: "long" },
  },
  {
    id: "alice", name: "Alice", accent: "British English", blurb: "Clear and precise, like a good teacher.",
    look: { backdrop: "#D8E3F0", skin: "#EBC3A4", hair: "#8A4A2A", top: "#273E66", style: "bob" },
  },
  {
    id: "chris", name: "Chris", accent: "American English", blurb: "Relaxed and down-to-earth.",
    look: { backdrop: "#DDE7D3", skin: "#D7A57E", hair: "#4A3020", top: "#58653A", style: "short" },
  },
  {
    id: "george", name: "George", accent: "British English", blurb: "Calm and curious, a good storyteller.",
    look: { backdrop: "#EADFD0", skin: "#E3B08E", hair: "#B9B6B0", top: "#6B4A35", style: "grey", glasses: true },
  },
];

export const DEFAULT_TUTOR = "avani";
export const TUTOR_KEY = "bol.tutor";

export const tutorById = (id: string | null | undefined): Tutor =>
  TUTORS.find((t) => t.id === id) ?? TUTORS.find((t) => t.id === DEFAULT_TUTOR)!;
