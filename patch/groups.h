/* groups.txt: the card's artist groups and aliases for the artist page's sections (docs/modules/artists.md "Sections").
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * One rule a line (LF, CRLF or a bare CR ends it), `#` comments and blank lines skipped, a UTF-8 BOM stripped. A line's first `:` or `=` decides its kind, so a
 * name cannot hold either:
 *   The Shadow Ring: Graham Lambkin; Tim Goss; Darren Harris      (a group and its members)
 *   Graham Lambkin = Kye                                          (a name and its aliases)
 * A line with neither is ignored. Every name is compared by its artist key (patch/common.c m1_artist_key: trimmed, ASCII case folded, a leading
 * "The " dropped), so "Shadow Ring" is "The Shadow Ring". A member or alias equal to the rule's own name, a repeat within a rule and a blank name
 * are skipped; a rule left with no name counts for nothing.
 */
#pragma once

#define GR_FILE "/mnt/mmc/groups.txt"
#define GR_MAX_BYTES 65536 /* only the file's first 64 KB is read, cut back to whole lines */
#define GR_MAX_RULES 512 /* rules past this are dropped */
#define GR_PER 16 /* names a rule keeps; further names are dropped */

/* The file read again when its size or mtime changed (else the rules held). The rule count; 0 when the file is absent, empty or holds no rule
 * (or there is no memory: the next call tries again). */
int gr_load(void);
/* The keys of the groups that list `key` as a member, at most max into out, in file order, each once; the count. */
int gr_groups_of(unsigned key, unsigned *out, int max);
/* The keys of `key`'s other names: in each alias rule that names it (as the name or an alias), the rule's name and aliases other than `key`; at most max, in file order, each once. */
int gr_aliases_of(unsigned key, unsigned *out, int max);
/* The group `key`'s members as written (trimmed; valid until the next gr_load that reads the file again), at most max, in file order, each once. */
int gr_members_of(unsigned key, const char **out, int max);
