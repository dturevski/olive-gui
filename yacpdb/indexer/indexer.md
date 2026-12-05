# The YACPDB query language guide

[TOC]

## Synopsis
This document tries to be most accurate and up-to-date reference manual to the the query
language supported by the YACPDB - an online database of chess problems.

## Preface
### The goals
The main goal is to design and document a set of [predicates](https://en.wikipedia.org/wiki/Predicate_(mathematical_logic)) that partially describe the content of the chess compositions.

Key features to achieve:
* The predicates design should be as clear and unambigous as possible
* The predicates design should facilitate the database search

What this project is **not**:
* This project is not a tool for *extensive* description of the content of the chess composition
* This project does not have any relation to artistic or aestetic evaluation of the chess compositions
* This project is not a revisiting of the existing chess problem terminology.


### Predicate naming, arity and design. Priorities.

When there is no consensus in the community regarding the exact definition of a certain term ("switchback" is one good example) it is preferred to choose a new name for predicate that was not used before in chess composition.

## Query language

### Informal definition

Apart from providing basic logic operators to combine the predicates, the query language includes support for
**pattern match counts**. While `Predicate(x, y, z)` means that pattern was found in entry, using
`Predicate(x, y, z) > N` allows to constraint the number of times the pattern was found.

[Cheatsheet](http://yacpdb.org/#static/ql-cheatsheet)

### Formal definition

#### Tokens
* INT - decimal non-negative integer literal
* TCS - alphanumeric string in TitleCase
* STR - utf8 string literal
* CMP - comparison operator: '>', '<', '='

#### Rules

The query language grammar defined in [Backus–Naur form](https://en.wikipedia.org/wiki/Backus%E2%80%93Naur_form):

* Param := INT | STR
* ParamList := Param | Param, ParamList
* Predicate := TCS | TCS(ParamList)
* Expression := Predicate | Predicate CMP INT
* Expression := (Expression)
* Expression := NOT Expression
* Expression := Expression AND Expression
* Expression := Expression OR Expression

Logical operators precedence is NOT > AND > OR, i.e.:
* NOT A AND B = (NOT A) AND B
* A OR B AND C = A OR (B AND C)


### YACPDB implementation notes
* Wildcard character is `*` (asteriks)
* `Predicate` is equivalent to `Predicate > 0`
* String literals may be 'single quoted' or "double quoted", they may not include a single or a double quote character respectively. String literals that include both single and double quote are not supported. In simple cases a string literal may be accepted without quotes.
* For a 0-nary predicate the only supported syntax is `PredicateName`, using `PredicateName()` would yield an error

## Definitions

* **Board configuration** is an explicit description of the game state, including:
  * Board size and shape
  * Pieces nature and placement
  * Side to play
  * Castling and en passant rights
  * Fairy conditions in effect

* **Board alteration** is any action that alters the board configuration. Alterations include:
  * Chess moves, played by the rules in effect
  * Twinning actions
  * Null moves (which only alter the side to play)

* **Solution tree** is a directed rooted [tree](https://en.wikipedia.org/wiki/Tree_(graph_theory)), whose vertices are board configurations and edges are board alterations. The diagram position of the chess composition (except for retros) is the root of the tree. The final positions are the leaves of the tree.

  *TODO: Retros*

* The **line of play** is a path from the root to the one of the leaves in the solution tree.

* A piece **visits** a square if it occupies the square in question
  1) in the initial position,
  2) after a completed move
  3) after a twinning.

  In other words, the visiting occurs in the position that is a vertex in the solution tree.

  *Examples:* Circe-reborn piece visits the rebirth square. Anti-Circe-reborn piece did not
  visit the capture square (this may seem counter-intuitive at first, but it is consistent: we do not care which
  squares the piece *passed* while making a move, we only care where it has *arrived*).

## Predicate parameter domains
(ordered alphabetically)
* **BOOLEAN**: true or false
* **COLOR**: a single character 'w', 'b' or 'n' for white, black and neutral, respectively
* **DATE**: a date in YYYY[-MM[-DD]] format
* **INTEGER**: any integer number
* **REFTYPE**: "author", "judge", "versionist", "corrector", "source", "reprint", "tourney" or "keyword"
* **TRANSFORMATIONS**: "All", "Mirror" or "None"
* **PIECE**: concatenation of COLOR and PIECENAME
* **PIECENAME**: one- or two-letter piece code, as defined by the [Popeye](https://github.com/thomas-maeder/popeye) solving software (english input)
* **STRING**: unicode character string

## Predicates

### Metadata predicates

Same meaning as in the YACPDB search form. Metadata predicates do not involve analysis of the solution.

* `Matrix(STRING piecelist)`

	The relative position of the pieces matches that of the **piecelist**.
    Fairy pieces are ok, e.g. `Matrix("wKa1 nNHh8")` (nNH = neutral nightrider-hopper)

* `MatrixExtended(STRING piecelist, BOOLEAN xshift, BOOLEAN yshift, TRANSFORMATIONS transformations)`

	More control over the matrix searches. Additional parameters identify which translations and
	transformations of the search pattern are to be enabled. Wildcards * default to "true" and "All".

* `Entity(REFTYPE type, STRING name)`

	Matches entries that are linked to the entity (person, publication source, composing tourney)
	named `name` with the link type of `type`. Use this predicate for role-specific
	person searches, for example `Entity("author", name)` for authors only.

* `Author(STRING name)`

	Matches a person named **name** as an author, versionist or corrector.
	Judge-only links do not match; use `Entity("judge", name)` to search judges.
	The name supports SQL LIKE wildcards (`%` and `_`). Each matching entry is returned
	once even when the person has several roles. For role-specific searches, use `Entity`.

* `EntityId(REFTYPE role, INTEGER id)`

	Matches entries linked to the exact entity **id** in the specified **role**.
	All REFTYPE roles are supported, including judge. Unlike `Entity`, this predicate
	does not match names, transliterations or SQL LIKE patterns. Both parameters must
	be concrete: the role must be supported and the ID must be a positive integer;
	wildcards are not accepted. A missing entity ID returns no matches. Each entry
	is returned once even if several links match.

* `ContributorId(INTEGER id)`

	Matches entries linked to the exact person entity **id** as an author, versionist
	or corrector, the same creative roles searched by `Author(name)`. Judge-only
	links are excluded; use `EntityId("judge", id)` to search judges. These are
	composition people, not wiki accounts or revision authors. The ID must be a
	positive integer; wildcards are not accepted. Missing IDs and IDs of non-person
	entities return no matches. Each entry is returned once even if the person has
	several qualifying roles.

* `PublishedInId(INTEGER id)`

	Matches entries linked to the exact source entity **id** as an original
	publication (source) or a reprint (reprint). The ID must be a positive integer;
	wildcards are not accepted. Missing IDs and IDs of non-source entities return
	no matches. Each entry is returned once even if the source has both roles.
	Combine exact-ID predicates with AND for associations, for example
	`ContributorId(123) AND PublishedInId(789)` or
	`ContributorId(123) AND EntityId("keyword", 321)`.

* `Source(STRING name)`

	Same as `Entity("source", name)`
	
* `Reprint(STRING name, STRING type, DATE publishedAfter)`

    Matches entries with at least one reprint satisfying all three filters.
    **type** is the source entity's type, for example `solving event`.
    Each parameter accepts `*` to omit that filter. Name and type also accept
    SQL LIKE patterns (`%` for any sequence, `_` for one character).
    Dates follow `PublishedAfter`: `YYYY` means after December 31 of the previous
    year, `YYYY-MM` means after the last day of the previous month, and
    `YYYY-MM-DD` means strictly after that day. A partial reprint date uses its
    earliest day (January 1 for a year, the first of the month, or the start
    year for a year span). Undated reprints match only when the date filter is `*`.
    Original publications are excluded. Multiple matching reprints return an entry once.

    `Reprint(*, 'solving event', '2025')` finds solving use since January 1, 2025.
    `Reprint("International Solving Contest", *, '2025') AND NOT Reprint("International Solving Contest", *, '2026')`
    finds entries used in ISC in 2025 with no ISC use in 2026 or later.

* `ReprintType(STRING type)`

    Matches entries with at least one of the reprints having the type **type**. The primary purpose of this 
    predicate is to filter problems that were used (or never used) in solving competitions. Check the
    [entity format documentation](../schemas/yacpdb-entities.md) for the list of possible source types.
    
    *Example:* [ReprintType("solving event")](https://yacpdb.org/#q/ReprintType("solving%20event")/1)

* `SourceId(STRING sourceid)`
* `IssueId(STRING issueid)`
* `PublishedAfter(DATE date)`
* `Stip(STRING regex)`
* `Option(STRING option)`

	`Option(*) = 0` for no options / fairy conditions.

* `Keyword(STRING keyword)`
* `PCount(COLOR color)`

    Number of pieces of the specified **color** matches the constraint.
    Use `PCount(*)` to constraint the total number of pieces.

* `With(STRING pieces)`
    
    The diagram position contains the listed pieces.
    
    *Example:* [With("wR wR wR")](http://yacpdb.org/#36411) - three or more white rooks on board.

* `Fairy`

    There are fairy pieces or conditions in the titular (diagram) twin. No constraint on
    stipulation and non-titular twins.


### Realization dependant metadata predicates

* `Id(INTEGER id)`

    Search by internal integer identifier.

* `Text(STRING pattern)`

    Textual representation of the problem matches the **pattern**. In YACPDB the textual representation
    is the entry's YAML (which includes solution, comments, etc), you will probably need to use 
    wildcards, e.g. `Text('%dedicated to%mother%')`.



### Trajectories predicates


* `ClosedWalk(PIECE visitor, INTEGER length, BOOLEAN withCaptures)`

    In a single line of play the **visitor** changes the visited square **length**
    (>1) times (squares may be repeated) and returns to the starting square.

* `TraceBack(PIECE visitor, INTEGER count, BOOLEAN withCaptures)`

    Is a special case of `ClosedWalk` where visitor returns to the starting square via the
    exact reverse route. The **count** is half the length of the walk.

  *Example:* [TraceBack(wR, 1, true)](http://yacpdb.org/#83447)

  *Example:* [TraceBack(wB, 3, true)](http://www.yacpdb.org/#412960)

* `ArealCycle(PIECE visitor, INTEGER length, BOOLEAN withCaptures)`

    Is a special case of `ClosedWalk` where visited squares:
    1) Are all different
    2) Do not all belong to the same [straight line](https://en.wikipedia.org/wiki/Line_(geometry)).

    *Example:*
    [ArealCycle(wB, 7, true)](http://www.yacpdb.org/#412003)

    Note that the *signed* area of the 8-shaped polygon in the example is zero,
    while the unsigned area is 4.


* `LinearCycle(PIECE visitor, INTEGER length, BOOLEAN withCaptures)`

    Same as `ArealCycle`, but the squares all lie on the same straight line.

    *Example*: [ClosedWalk(wB, 7, false) +
    LinearCycle(wB, 3, false)](http://www.yacpdb.org/#86606)

* `PW(INTEGER count)`

  PlatzWechsel: **count** (>1) pieces cyclically exchange their squares in one line of play.

* `PWPiece(PIECE participant)`

  The **participant** takes part in `PW`. To avoid ambiguity when pieces change their types
  during the solution, **participant** is the type the piece has when the pattern has just completed. E.g. in:
  "1. a7-a8=B Rb7-a7 2.Ba8-b7"
  there is `PWPiece(wB)`, not `PWPiece(wP)`
  
  *Example*:
  [PW(2) + PWPiece(wK) + PWPiece(wR)](http://yacpdb.org/#76735)
  

* `Star(PIECE visitor)`

  The **visitor** visits each square from the set (related to the visitor's prior
  position) in different lines of play. The set is [(1, 1), (1, -1), (-1, 1), (-1, -1)].
  The visitor starting position does not have be its diagram position.

   *Example:* [Star(bK)](http://yacpdb.org/#49265)


* `BigStar(PIECE visitor)`

  Same as `Star`, the set is [(2, 2), (2, -2), (-2, 2), (-2, -2)]

* `Cross(PIECE visitor)`

  Same as `Star`, the set is [(0, 1), (0, -1), (-1, 0), (1, 0)]

* `BigCross(PIECE visitor)`

  Same as `Star`, the set is [(0, 2), (0, -2), (-2, 0), (2, 0)]

* `Wheel(PIECE visitor)`

  Same as `Star`, the set is [(1, 2), (2, 1), (2, -1), (1, -2), (-1, -2), (-2, -1), (-2, 1), (-1, 2)]

* `Albino(PIECE visitor)`

  Same as `Star`, the set is [(-1, -1), (1, -1), (0, -1), (0, -2)]. The visitor does not
  necessarily start from the 2nd rank.

  *Example*: [PseudoAlbino(wP)](http://yacpdb.org/#44165)

* `Pickaninny(PIECE visitor)`

  Same as `Star`, the set is [(-1, 1), (1, 1), (0, 1), (0, 2)]. The visitor does not
  necessarily start from the 7th rank.

* `CornerToCorner(PIECE visitor)`

   The **visitor** visits two different corner squares in a single line of play.

  *Example*: [CornerToCorner(wK)](http://yacpdb.org/#341021)

* `FourCorners(PIECE visitor)`

  The **visitor** visits (not necessarily in a single line of play) the squares a1, a8, h1 and
  h8

  *Example*: [FourCorners(wQ)](http://yacpdb.org/#297)

* `Excelsior(PIECE promotion, INTEGER length)`
  
    A black or white pawn-like piece (pawn, berolina, superpawn) makes **length** moves and promotes into **promotion**.


### Miscellaneous predicates with fairy support


* `Phases`

   How many there are distinct first moves (actual or null) in the solution, counted across all twins.
   If the problem has only set lines then each is considered a distinct phase, otherwise all set lines are
   counted as one phase (e.g. direct #2 with set play has 2 phases, no matter how many variations are there in
   the set play).
   
* `Twins`

   How many there are twins (a problem without twins has `Twins = 1`).
   
   *Example*: [Twins = 27](http://yacpdb.org/#435307)

* `ZilahiPiece(PIECE actor, BOOLEAN unmoved)`

   In one line of play **actor** is making the final move for the side that is to complete the sipulation
   (checkmates or stalemates, not refutes the try). In another line of play this piece
   is captured. **unmoved** flag is set true when it is captured while not having made a move
   (being circe-reborn and such is not considered active move).
   
   *Example*: [ZilahiPiece(wR, true)](http://yacpdb.org/#88498)

* `Zilahi(INTEGER folds)`

   **folds** (>1) lines of play are connected in a circular way with `ZilahiPiece`s.

   *Example*: [Zilahi(5)](http://yacpdb.org/#45243)

### Twomover change patterns

Applicable to direct/self/reflex/semi-reflex play problems in two moves. In this section the two moves are considered
the same and labeled with one letter if they have identical
* Departure/arrival squares
* Departure/arrival piece types
* Departing piece origin square (including twin id, if the piece originated in twin by replacing another piece)

Other properties of the move are ignored (capture, rebirths, imitator moves etc).

### Orthodox

* `Models(INTEGER pins, BOOLEAN ideal)`

    Total count of different model or ideal mate/stalemate positions among the leaves of the solution tree.
    Note: by definition, there is no such thing as an ideal finale with pin.

### Helpmate Analyzer predicates

These are only applicable to orthodox helpmates

* `HundredDollar`

   HMA: _100-Dollar theme_
    
   A solution in 5 moves contains a white Excelsior and a black Excelsior with Knight promotions.
