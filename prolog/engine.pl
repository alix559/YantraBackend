%% HS tariff engine. Written once.
%%
%% Tariff content is not in this file. PostgreSQL rows supply node/4,
%% guard/2, exclusion/4, class_member/2, attr_domain/2 and attr_doc/2.
%% Guards are terms. Each one evaluates to true, false, or unknown(Attrs),
%% so a missing fact is not treated as false.

:- use_module(library(lists)).

:- dynamic attr/3, attr_unknown/2.
:- dynamic node/4, guard/2, exclusion/4.
:- dynamic class_member/2, attr_domain/2, attr_doc/2.

% --- three-valued conditions -------------------------------------------

% Bind the result in a fresh variable first. A caller that passes `true`
% or `unknown(_)` must fail when that is not the result, not be reported
% as an unknown condition.
eval_cond(Item, Cond, R) :-
    eval_cond_(Item, Cond, R0),
    !,
    R = R0.
eval_cond(_, Cond, _) :-
    throw(error(unknown_condition(Cond), eval_cond/3)).

eval_cond_(_, true, true).
eval_cond_(_, false, false).
eval_cond_(Item, eq(K, V), R) :- leaf(Item, K, X, X == V, R).
eval_cond_(Item, in(K, Vs), R) :- leaf(Item, K, X, memberchk(X, Vs), R).
eval_cond_(Item, isa(K, C), R) :- leaf(Item, K, X, class_member(C, X), R).
eval_cond_(Item, lt(K, N), R) :- leaf(Item, K, X, X < N, R).
eval_cond_(Item, lte(K, N), R) :- leaf(Item, K, X, X =< N, R).
eval_cond_(Item, gt(K, N), R) :- leaf(Item, K, X, X > N, R).
eval_cond_(Item, gte(K, N), R) :- leaf(Item, K, X, X >= N, R).
eval_cond_(Item, between(K, Lo, Hi), R) :- leaf(Item, K, X, (X >= Lo, X =< Hi), R).
eval_cond_(Item, not(C), R) :- eval_cond(Item, C, R0), k_not(R0, R).
eval_cond_(Item, all(Cs), R) :- maplist(eval_cond(Item), Cs, Rs), k_and(Rs, R).
eval_cond_(Item, any(Cs), R) :- maplist(eval_cond(Item), Cs, Rs), k_or(Rs, R).

% A known value is tested. A missing value is unknown, including when the
% user has already declined to answer: declining suppresses the question,
% it does not turn the condition false.
leaf(Item, K, X, Test, R) :-
    (   attr(Item, K, X)
    ->  ( call(Test) -> R = true ; R = false )
    ;   R = unknown([K])
    ).

k_not(true, false).
k_not(false, true).
k_not(unknown(A), unknown(A)).

k_and(Rs, false) :- memberchk(false, Rs), !.
k_and(Rs, R) :- unknown_attrs(Rs, As), ( As == [] -> R = true ; R = unknown(As) ).

k_or(Rs, true) :- memberchk(true, Rs), !.
k_or(Rs, R) :- unknown_attrs(Rs, As), ( As == [] -> R = false ; R = unknown(As) ).

unknown_attrs(Rs, As) :-
    findall(A, (member(unknown(L), Rs), member(A, L)), As0),
    sort(As0, As).

% --- validation and vocabulary drift ------------------------------------

valid_value(K, V) :-
    (   attr_domain(K, number)
    ->  number(V)
    ;   attr_domain(K, Vs)
    ->  memberchk(V, Vs)
    ;   true
    ).

invalid_attrs(Item, Bad) :-
    findall(K, (attr(Item, K, V), \+ valid_value(K, V)), Bad0),
    sort(Bad0, Bad).

cond_attr(eq(K, _), K).
cond_attr(in(K, _), K).
cond_attr(isa(K, _), K).
cond_attr(lt(K, _), K).
cond_attr(lte(K, _), K).
cond_attr(gt(K, _), K).
cond_attr(gte(K, _), K).
cond_attr(between(K, _, _), K).
cond_attr(not(C), K) :- cond_attr(C, K).
cond_attr(all(Cs), K) :- member(C, Cs), cond_attr(C, K).
cond_attr(any(Cs), K) :- member(C, Cs), cond_attr(C, K).

drift(Missing) :-
    findall(K, (
        ( guard(_, G) ; exclusion(_, G, _, _) ),
        cond_attr(G, K),
        \+ attr_domain(K, _)
    ), Ks0),
    sort(Ks0, Missing).

% --- answers that were refused ------------------------------------------

finish_unknown(Item, Node, As, Path, Result) :-
    askable(Item, As, Ask),
    reverse(Path, P),
    (   Ask == []
    ->  Result = human_review(Node, As, P)
    ;   Result = insufficient_info(Node, Ask, P)
    ).

askable(_, [], []).
askable(Item, [A|As], Out) :-
    (   attr_unknown(Item, A)
    ->  askable(Item, As, Out)
    ;   Out = [A|Rest],
        askable(Item, As, Rest)
    ).

% --- exclusions, then children ------------------------------------------

classify(Item, Result) :-
    walk(Item, root, [], [], Result).

% Chapters is a ranked hint. A false guard skips that chapter. An unknown
% guard asks. unclassified tries the next hint.
classify_candidates(Item, [], unclassified(root, [])) :- !.
classify_candidates(Item, [Ch|Rest], Result) :-
    (   scoped(Item, Ch, Result0)
    ->  (   Result0 = unclassified(_, _)
        ->  classify_candidates(Item, Rest, Result)
        ;   Result = Result0
        )
    ;   classify_candidates(Item, Rest, Result)
    ).

scoped(Item, Ch, Result) :-
    chain_to(Ch, Chain),
    walk_chain(Item, Chain, [], [], Result).

chain_to(Node, Chain) :- chain_to_(Node, [], Chain).
chain_to_(root, Acc, Acc) :- !.
chain_to_(Node, Acc, Chain) :-
    node(Node, Parent, _, _),
    chain_to_(Parent, [Node|Acc], Chain).

walk_chain(Item, [N|Ns], Path, Seen, Result) :-
    guard(N, G),
    eval_cond(Item, G, R),
    walk_chain_(R, Item, N, Ns, Path, Seen, Result).

walk_chain_(false, _, _, _, _, _, _) :- !, fail.
walk_chain_(unknown(As), Item, N, _, Path, _, Result) :- !,
    finish_unknown(Item, N, As, Path, Result).
walk_chain_(true, Item, N, [], Path, Seen, Result) :- !,
    walk(Item, N, [N|Path], Seen, Result).
walk_chain_(true, Item, N, Ns, Path, Seen, Result) :-
    (   exclusion_result(Item, N, [N|Path], [N|Seen], Result)
    ->  true
    ;   walk_chain(Item, Ns, [N|Path], [N|Seen], Result)
    ).

walk(Item, Node, Path, Seen, Result) :-
    (   memberchk(Node, Seen)
    ->  reverse(Path, P),
        Result = excluded(Node, Node, 'redirect loop')
    ;   Seen1 = [Node|Seen],
        (   exclusion_result(Item, Node, Path, Seen1, Result)
        ->  true
        ;   walk_children(Item, Node, Path, Seen1, Result)
        )
    ).

exclusion_result(Item, Node, Path, Seen, Result) :-
    findall(C-Redir-Note, exclusion(Node, C, Redir, Note), Exs),
    Exs \== [],
    maplist(eval_ex(Item), Exs, Tagged),
    (   member(true-Redir-Note, Tagged)
    ->  land(Item, Node, Redir, Note, Seen, Result)
    ;   ex_unknowns(Tagged, As),
        As \== []
    ->  finish_unknown(Item, Node, As, Path, Result)
    ;   fail
    ).

eval_ex(Item, C-Redir-Note, true-Redir-Note) :-
    eval_cond(Item, C, true), !.
eval_ex(Item, C-Redir-Note, unknown(As)-Redir-Note) :-
    eval_cond(Item, C, unknown(As)), !.
eval_ex(_, _-_-_, false-_-_).

ex_unknowns(Tagged, As) :-
    findall(A, (member(unknown(L)-_-_, Tagged), member(A, L)), As0),
    sort(As0, As).

% A redirect into a node we have encoded restarts the walk there and keeps
% the note. A redirect at a code we have not encoded is the answer.
land(Item, From, Redirect, Note, Seen, Result) :-
    (   \+ node(Redirect, _, _, _)
    ->  Result = excluded(From, Redirect, Note)
    ;   guard(Redirect, G),
        eval_cond(Item, G, R),
        land_(R, Item, From, Redirect, Note, Seen, Result)
    ).

land_(false, _, From, Redirect, Note, _, excluded(From, Redirect, Note)) :- !.
land_(unknown(As), Item, From, NoteRedirect, Note, _, Result) :- !,
    finish_unknown(Item, NoteRedirect, As, [], Inner),
    Result = via(From, Note, NoteRedirect, Inner).
land_(true, Item, From, Redirect, Note, Seen, via(From, Note, Redirect, Inner)) :-
    walk(Item, Redirect, [Redirect], Seen, Inner).

walk_children(Item, Node, Path, Seen, Result) :-
    findall(C-R, (node(C, Node, _, _), guard(C, G), eval_cond(Item, G, R)), CRs),
    findall(C, member(C-true, CRs), Trues),
    branch(Trues, CRs, Item, Node, Path, Seen, Result).

branch([C], _, Item, _, Path, Seen, Result) :- !,
    (   node(_, C, _, _)
    ->  walk(Item, C, [C|Path], Seen, Result)
    ;   reverse([C|Path], P),
        Result = classified(C, P)
    ).
branch([C1, C2|Cs], _, _, Node, Path, _, ambiguous(Node, [C1, C2|Cs], P)) :- !,
    reverse(Path, P).
branch([], CRs, Item, Node, Path, _, Result) :-
    findall(R, member(_-R, CRs), Rs),
    unknown_attrs(Rs, As),
    (   As == []
    ->  reverse(Path, P),
        Result = unclassified(Node, P)
    ;   finish_unknown(Item, Node, As, Path, Result)
    ).

% --- line protocol for the Python layer ---------------------------------

emit(via(From, Note, Redirect, Inner)) :- !,
    emit(Inner),
    write('via_from '), writeq(From), nl,
    write('via_redirect '), writeq(Redirect), nl,
    write('via_note '), writeq(Note), nl.
emit(classified(Code, Path)) :-
    write('status classified'), nl,
    write('code '), writeq(Code), nl,
    emit_path(Path).
emit(insufficient_info(Node, As, Path)) :-
    write('status insufficient_info'), nl,
    write('node '), writeq(Node), nl,
    emit_atoms('attrs', As),
    emit_path(Path),
    emit_questions(As).
emit(human_review(Node, As, Path)) :-
    write('status human_review'), nl,
    write('node '), writeq(Node), nl,
    emit_atoms('attrs', As),
    emit_path(Path).
emit(excluded(Node, Redirect, Note)) :-
    write('status excluded'), nl,
    write('node '), writeq(Node), nl,
    write('redirect '), writeq(Redirect), nl,
    write('note '), writeq(Note), nl.
emit(ambiguous(Node, Cands, Path)) :-
    write('status ambiguous'), nl,
    write('node '), writeq(Node), nl,
    emit_atoms('candidates', Cands),
    emit_path(Path).
emit(unclassified(Node, Path)) :-
    write('status unclassified'), nl,
    write('node '), writeq(Node), nl,
    emit_path(Path).
emit(invalid(Bad)) :-
    write('status invalid'), nl,
    emit_atoms('attrs', Bad),
    emit_questions(Bad).

emit_path(Path) :-
    emit_atoms('path', Path),
    forall(member(Id, Path), (
        node(Id, _, Level, Desc),
        write('step '), writeq(Id), write(' '), writeq(Level), write(' '), writeq(Desc), nl
    )).

emit_atoms(Tag, As) :-
    write(Tag),
    forall(member(A, As), (write(' '), writeq(A))),
    nl.

emit_questions(As) :-
    forall(member(A, As), (
        ( attr_doc(A, Doc) -> true ; Doc = A ),
        write('question '), writeq(A), write(' '), writeq(Doc),
        (   attr_domain(A, Vs),
            is_list(Vs)
        ->  forall(member(V, Vs), (write(' '), writeq(V)))
        ;   true
        ),
        nl
    )).
