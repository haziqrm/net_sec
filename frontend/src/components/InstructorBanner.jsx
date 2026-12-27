// The line on every screen of Instructor Mode, in its top bar. What a screen adds, such as
// the way back to the level selection, comes after it.

/** @param {{children?: any}} props */
export default function InstructorBanner({ children }) {
  return (
    <div className="instructor-banner">
      <p id="instructor-banner">Instructor Mode. Nothing here is logged.</p>
      {children}
    </div>
  );
}
